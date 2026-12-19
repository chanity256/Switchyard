<!-- 规格定位：Sirchmunk（Agentic FAST / DEEP，经 HTTP sidecar）与生产 Hybrid Search 的对比评测规格（SB 系列）。基线：S / SX / KE / AC / CER / RMU 系列均已收口冻结（frozen/ 现有最大编号 24）。只读旁路：独立门控评测脚本 + 离线单测，不改 `src/` 检索算法、不改 `config/settings.yaml` 默认值、不改 `EvalRunner` / `EvaluationService` / `scripts/evaluate.py`。姊妹规格：LONGDOC_HYBRID_BENCHMARK_SPEC（LB）。 -->

# Sirchmunk 与 Hybrid Search 生产对比评测规格 (SIRCHMUNK_HYBRID_BENCHMARK)

> 版本：0.1 — 立项版（2026-12-04）：由提案立项为可执行规格，并按立项复核修订（官方 benchmark 基线描述、适配器与后端接口、生成模型不一致、存储与白名单隔离、DEEP 对 PDF 证据恒空、统计口径、成本预估与预算门、复用既有 SX0.4 工具链、出处勘误）。勘误清单见 §1.3。**1.0 — 收口冻结版（2026-12-06）**：SB0–SB5、SB8 交付（进度见 §5），验收清单 7/7（§6）；SB6/SB7 门控未触发，经用户裁决移入 followups 台账。
>
> 起源与决策依据：提案存档 [sirchmunk-hybrid-benchmark_backlog_frozen.md](../frozen/sirchmunk-hybrid-benchmark_backlog_frozen.md)（该草案从未入库、不在 git 历史，且本规格对其多处事实与设计作了更正，故原文存档作对照；三问答案经修订并入 §1.2）。起源为会话调研（2026-12-04，官方 [modelscope/sirchmunk/benchmarks](https://github.com/modelscope/sirchmunk/tree/main/benchmarks) 拆解、本项目 Sirchmunk 集成与既有测试盘点、Hybrid 生产链路与评估框架盘点；非文件来源）。契约依据 [03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md)（第 4 章进程隔离红线、S2.2 独立校准集纪律、S3 进度备注「真实 sidecar A/B 未执行」）、[05_SIRCHMUNK_EXTENSION_SPEC_frozen.md](../frozen/05_SIRCHMUNK_EXTENSION_SPEC_frozen.md)（SX0.4 基线、`zero_llm_path` 口径、SX5.3 流式线程泄漏）、[13_SIRCHMUNK_KNOWLEDGE_EVOLUTION_SPEC_frozen.md](../frozen/13_SIRCHMUNK_KNOWLEDGE_EVOLUTION_SPEC_frozen.md)（复用与演化默认关闭、上游钉 `b314e11`、`corpus_snapshot.sh`）、[18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md](../frozen/18_AGENTIC_COLLECTION_ISOLATION_SPEC_frozen.md)（collection 定界）、[24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md](../frozen/24_RERANKER_MULTILINGUAL_UPGRADE_SPEC_frozen.md)（Hybrid 精排新基线）
>
> 基线：`fork/main` `34245ca`；生产 Hybrid = Dense（`qwen3-embedding-8b`，2048 维）+ BM25 → RRF（`k=60`，`top_k_dense/sparse=20`，`top_k_final=10`）→ `BAAI/bge-reranker-v2-m3`（`top_m=10`，`max_length=1024`）；Sirchmunk sidecar 上游钉 `b314e11`，复用 / 演化关闭；frozen/ 现有最大编号 24
>
> 日期：2026-12-04
>
> 任务前缀：`SB`（取 `SIRCHMUNK_BENCHMARK` 首字母缩写；与既有 A–I / G / S / IR / V / MR / SX / KE / WC / LG / SD / WP / WS / SR / CMC / ERD / EJR / AR / RA / AC / TU / CER / OCR / PI / MS / RN / WR / RMU / AT / RR / LB 均不冲突）

## 目录

章节顺序对齐 [SPEC-TEMPLATE](../../.factory/skills/docs-governance/assets/SPEC-TEMPLATE.md)：

- 1 项目概述（1.1 结论速览 / 1.2 决策依据 / 1.3 立项复核勘误 / 1.4 前置决策 / 1.5 已核实现状）
- 2 核心目标与范围（2.1 In Scope / 2.2 Out of Scope）
- 3 技术选型与模块设计（3.1 运行架构 / 3.2 对照组 / 3.3 隔离与公平性 / 3.4 测试集 / 3.5 指标口径 / 3.6 统计方法 / 3.7 运行协议 / 3.8 成本预估与预算门 / 3.9 复用的既有资产 / 3.10 已知代价与风险 / 3.11 选型理由）
- 4 测试方案
- 5 任务排期与进度（5.1 进度备注）
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私与许可证注记

---

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | 项目同时交付了生产 Hybrid（含 `bge-reranker-v2-m3` 精排）与 Sirchmunk `FAST` / `DEEP`，但 S3 规划的真实 A/B 从未执行，MR 台账 #1 的三档对比也未执行；仅有的实测（SX0.4 等）跑在仓库自身 10 道题上、无 Hybrid 对照、单轮波动约 ±5/30。无法回答两者在召回、精确度、多跳、问答正确率、新鲜度与延迟 / token 上各差多少、边界在哪 |
| 定位是什么？ | 只读旁路评测：独立门控脚本经 Chat 同源入口（`HybridChatRetriever` / `AgenticChatRetriever` + `AnswerGenerator`）装配各对照组，在隔离存储与冻结语料快照上跑；不替换、不改动任何生产链路 |
| 实施范围 | 承诺：SB0 前置核验与决策、SB1 语料与题集、SB2 隔离摄取与一致性、SB3 运行器与离线单测、SB4 Suite A 实测、SB8 归档；门控：SB5 Suite D 性能与规模、SB6 Suite C 新鲜度与 TCO、SB7 Suite B HotpotQA 外部锚点 |
| 主要代价 | 真实 token：仅 SB4 约 2,100 万 token 量级（§3.8，按 SX0.4 实测单次均值外推）；DEEP 单题十余秒、多 PDF 时可能超过生产 `timeout_s=30`；Judge 与人工抽检工作量 |

### 1.2 决策依据（承接提案三问，经立项修订）

1. **解决了哪个已经观察到的问题？**——两条检索体系都已上线，但没有任何同语料、同题、同生成模型口径下的量化对照：S3 只交付了离线框架（03 规格 S3 进度备注明确「真实 sidecar A/B 实验未执行」）；MR 台账 #1 的对比记表按用户决议延后；SX0.4 / SX3.2 / SX4.2 / KE2 都只在仓库自身 10 道题上测 Sirchmunk 单边。因此 `USAGE_GUIDE` 的选档建议、`auto` 默认化决策、AT 第三路的收益评估都缺少依据。
2. **是否有更简单、改动更小的方案？**——有，且已采纳：不改 `EvalRunner` / `scripts/evaluate.py` / `EvaluationService`，沿用 SX0.4 / KE2 / RMU0 的做法写独立门控脚本，并直接复用 `scripts/sirchmunk/` 已有的 SX0.4 工具链（§3.9）。更小的「只把 `scripts/sirchmunk/compare.py` 换语料再跑一遍」不足以回答问题：它没有 Hybrid 对照、不做生成层评价、不隔离存储，也没有显著性检验。先跑 Suite A，拿到结论后再决定是否触发 Suite C / D / B 以及是否把指标回流 `evaluate.py`。
3. **如何确认有效？**——指标、对齐、统计、盲审映射、成本拟合全部有零网络 fake 注入的离线单测并进 `pytest tests`；门控实测产出按题型分桶、带区间估计与预注册检验的报告（§3.5、§3.6）；全程走 Chat 同源入口，`scripts/check_redlines.py` 保持 0 违规。

### 1.3 立项复核勘误（对原提案的更正）

以下每条都经代码、本机配置或官方仓库原文核实（2026-12-04）：

| # | 原提案表述 | 核实结果 | 本规格处理 |
|---|------------|----------|------------|
| 1 | 官方内置 `HybridRAGBaseline` 默认 `dense_backend="hash"`、`max_files=5000`、`max_chunks=80000` | **原提案表述属实（2026-12-05 再核验更正立项复核）**：本地 `b314e11` checkout 即含 `benchmarks/baselines/hybrid_rag.py:42` 的 `HybridRAGBaseline`，默认 `dense_backend="hash"`（`HYBRID_RAG_DENSE_BACKEND` 可覆盖）、`dense_dim=256`、`chunk_words=220` / `overlap=40`、`bm25/dense_top_k=20`、`final_top_k=5`、`rrf_k=60`、`max_files=5000`、`max_file_chars=300_000`、`max_chunks=80_000`；`dense_index.py` 的 `LightweightDenseIndex` 支持真实 embedding 后端但默认不用。立项复核时仅查到 `lexical.py` / `external.py`，漏了 `hybrid_rag.py` | 结论不变（hash 随机投影不是真实 embedding，官方 `hybrid_rag` 基线仍远弱于本项目生产 Hybrid：真实 2048 维 embedding + 精排，不可作对照）；事实描述恢复原提案口径并补全参数；SB7 触发前按固定 commit 复核 |
| 2 | 可直接对比官方结果 | 官方 benchmark 基于上游 `main`（2026-08 已含 DEEP rich 输出、rga 并发与熔断等改动），本机 sidecar 钉在 `b314e11`（KE0）。两者行为不同 | 官方数字只作口径不同的旁证；SB7 仅复用题目与语料，不复用其结果 |
| 3 | `AgenticRouteAdapter.retrieve()`（`adapter.py:114`）硬编码 `mode="FAST"` | 适配器未传 `mode`，`AgenticSearchRequest.mode` 默认 `"FAST"`（`src/libs/agentic_search/base_agentic_search.py:69`）；配置 `agentic_search.mode` 不被该适配器读取。效果相同：`evaluate.py` 跑不了 DEEP | 表述更正；DEEP 走 `AgenticChatRetriever(mode="DEEP")`（§3.2） |
| 4 | `SirchmunkHttpBackend(mode="DEEP", allow_deep=True)` | 构造签名为 `SirchmunkHttpBackend(config, *, transport=None)`（`http_backend.py:53`）；`mode` 是每次请求的 `AgenticSearchRequest.mode`；`allow_deep` 是 MCP 工具（`mcp_server/tools/agentic_search.py:273`）与 `AgenticChatRetriever`（`chat_retrievers.py:118`）层的门控，不是后端参数 | 对照组改为经 `AgenticChatRetriever` 装配，自动带 PathGuard、collection 定界与 `allow_deep` 门控 |
| 5 | Hybrid 与 Sirchmunk 端到端「统一使用同一生成模型」 | 不成立：主 `llm` 为 OpenCode `deepseek-v4.1-flash`（`config/settings.yaml:6-8`），本机 `.env-sirchmunk` 为 DeepSeek 直连 `deepseek-v4-flash`。Sirchmunk 答案由 sidecar 内 LLM 生成，Chat 直通（`engine.py:373`），不经 `AnswerGenerator` | 列为决策 D3；报告必须写明两侧实际模型与端点 |
| 6 | 「当前生产配置」 | 工作区 `config/settings.yaml` 有未提交改动：`chunk_refiner` / `metadata_enricher` 的 `use_llm`、`image_captioner`、`ingestion.ocr`、`mode_router`、`tree_search` 均被打开，仓库默认均为关闭。`use_llm` 会改写 chunk 文本，直接影响 Hybrid 召回与建库成本 | 基线口径列为 D2，与 LB 规格同口径；每次运行落配置快照 |
| 7 | 未提存储隔离 | 摄取默认写生产 `data/db/`（Chroma、BM25、摄取历史、图片库）；collection 定界读摄取历史 `data/db/ingestion_history.db`（`file_integrity.py:41`）。直接摄取评测语料会污染用户数据，且与用户已有文档混在一起 | 隔离存储为 SB2 硬性验收（§3.3） |
| 8 | 语料快照放 `cache/benchmarks/` 即可被两侧检索 | `agentic_search.allowed_roots` 只有 `./data/documents` 与 `./data/uploads`，PathGuard 会拒绝 `cache/` 下路径；`cache/` 与 `data/` 均被 `.gitignore` 忽略，sidecar 的 rg / rga 是否遍历忽略目录下的文件需实测 | 进程内覆盖白名单 + SB0 金丝雀探针（§3.3） |
| 9 | 未提 DEEP 处理 PDF 的已知缺陷 | [PAGEINDEX_FOLLOWUPS_SPEC.md](../frozen/33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) 2.2：`b314e11` 上 DEEP 检索 PDF 时 source snippet 恒空 | 预注册为已知缺陷：PDF 题 L1 单列，`evidences` 与 `evidences ∪ source_files` 两个口径分开报告（§3.5） |
| 10 | `EvalRunner` 与 `scripts/evaluate.py:377` 绕过 Reranker | `eval_runner.py:135` 属实；`evaluate.py:377` 是 `hybrid+agentic` 分支，`hybrid` 分支经 `build_runner` 走 `EvalRunner`；另 `EvaluationService`（`evaluation_service.py:73`）同样裸构造 `HybridSearch` | 表述更正；三处都不改，评测脚本自行经 `QueryService` 装配 |
| 11 | `RagasEvaluator` 恒抛 `ValueError` 被「静默隔离」 | `RagasEvaluator` 缺 `answer` 时确实抛 `ValueError`；`CompositeEvaluator` 把异常写成 error 字符串返回（LB 规格 §1.3 #12 已核实），并非完全静默 | 表述更正；本规格不用 RAGAS 作主指标 |
| 12 | 「34 个离线单测文件（502 用例）+ 3 个集成测试文件（64 用例）」 | 未给出文件集合口径，无法复现 | 删去计数，改为列举相关测试文件（§4） |
| 13 | `FAST` 单文件 ≤40k 字符 | 仓库文档与代码中无此数字的出处 | 列为 SB0 核验项（在 `b314e11` 源码确认 FAST 读取上限与 DEEP `top_k_files` 语义） |
| 14 | 「DEV_SPEC §9.5 禁止在评估集调参」 | 主规格无 §9.5；[15_MODE_ROUTER_SPEC_frozen.md](../frozen/15_MODE_ROUTER_SPEC_frozen.md) 已勘误：该纪律的出处是 03 规格 S2.2（独立校准集，禁用 golden set 调参） | 引用改为 03 规格 S2.2 |
| 15 | 未提可复用资产 | `scripts/sirchmunk/` 已有 `compare.py`（FAST/DEEP、telemetry、睡眠检测、泄题排除 `exclude_patterns`）、`aggregate_rounds.py`、`latency_report.py`、`rg_baseline.py`（G0 裸 rg 基线）、`corpus_snapshot.sh`、`ke2_experiment.py`（成对 bootstrap） | 复用而非重写（§3.9）；裸 rg 增为可选对照组 |
| 16 | 未估算成本 | SX0.4 实测 FAST 30 次共 1,009,130 token（约 33.6K/次），DEEP 30 次共 1,373,800 token（约 45.8K/次） | 成本预估与预算门（§3.8，D5） |
| 17 | 非确定性模式「至少 3 轮」即可做 McNemar | McNemar 需要每题一个二值结果，3 轮如何二值化未定义；Hybrid 检索确定但生成不确定，原提案只给 Hybrid 跑 1 轮精度 | 二值化与轮次口径写死（§3.6、§3.7） |
| 18 | 语料可含 `.py` 文件直摄 | 摄取管线按双登记约束只注册 `.docx/.html/.md/.pdf/.pptx/.xlsx`，`.py` / `.yaml` 无 loader（2026-12-05 SB2 实测） | 语料构建生成「代码围栏孪生 `.md`」（内容逐字节含原文），8 道题 `expected_sources` 机械加 `.md` 后缀（v2 冻结，用户确认） |
| 19 | 大 md 含图片引用可正常摄取 | 正文散文提到 `` `[IMAGE: {image_id}]` `` / `` `![]()` `` 语法即触发：chunker 把散文当占位符派发空 `images` 列表，`_chroma_safe_value` 原样透传空列表，Chroma 拒收 → 整文件摄取失败（2026-12-05 SB2 实测；产品缺陷，非基准问题） | `src/libs/vector_store/chroma_store.py` 一行修复（空列表按不可存丢弃）+ 单测；已在 SB 分支附带提交，不影响检索行为与基准公平性 |

### 1.4 前置决策

| # | 决策点 | 结论 / 建议 | 状态 |
|---|--------|-------------|------|
| D1 | 任务前缀与流转 | `SB`；提案存档（原提案未入库且被大幅更正） | 已定 |
| D2 | 基线配置口径 | **建议 a**（与 LB 规格 D2 一致）：以仓库已提交的 `config/settings.yaml` 默认值为基线，仅在进程内覆盖 `agentic_search.enabled=true`、`allowed_roots`（§3.3）与各对照组参数；工作区未提交改动不进基线。备选 b：以本机工作区配置为准（`use_llm` 等打开），报告逐项列出与默认值的差异，并把摄取 LLM 成本计入 TCO | 已定（2026-12-05 终裁：a） |
| D3 | 生成模型对齐 | **已定（2026-12-05 终裁：a）**：评测期间把 sidecar 的 `LLM_MODEL_NAME` 与主 `llm.model` 对齐到同一模型（端点可不同，须记录），L2 结论按「同模型」解读。备选 b（未采纳）：保持现状（`deepseek-v4-flash` vs `deepseek-v4.1-flash`），L2 结论只作「系统级」对比，并加一组 `Hybrid-Prod` 改用 sidecar 同款模型生成的对照 | 已定 |
| D4 | Judge 模型与采信门槛 | **已定（2026-12-05 终裁）**：Judge 采用 OpenCode `custom:glm-5.3-Flash-2`（与两侧 DeepSeek 系生成模型异家族）；确定性指标优先，Judge 只裁语义等价、忠实度与拒答；人工抽检 ≥ 15% 样本，判定一致率 ≥ 0.85 才采信，否则先修 rubric 再重判 | 已定 |
| D5 | 预算确认门 | SB4–SB7 均花真实 token，执行前须用户确认，确认时附 §3.8 估算与 SB1 实测语料体量（PI0.4b / PI0.6 / KE2 先例） | 已定 |
| D6 | Suite A 语料来源 | **建议 a**：只用可公开语料（本仓库文档与代码、公开 PDF / DOCX / XLSX、自建中英文样本），归档报告可附脱敏案例。备选 b：含本机私有文档，原文与逐题明细只留 `cache/`，归档只含聚合指标 | 已定（2026-12-05 用户终裁：**a 只用公开语料**；官方 benchmark 核验结论见 §5.1——官方不附带任何语料数据，Suite A 仍须自建公开语料） |
| D7 | 实现入口 | 独立门控脚本，不改 `EvalRunner` / `evaluate.py` / `EvaluationService`（§1.2 第 2 问） | 已定 |

### 1.5 已核实现状

#### 1.5.1 官方 `modelscope/sirchmunk/benchmarks`

- `benchmarks/framework/registry.py` 注册 6 个 benchmark：`hotpotqa`、`setup_cost`、`freshness`、`storage_overhead`、`source_fidelity`、`warm_reuse`。`hotpotqa` 是唯一完整 QA 套件；其余 5 个是机制探针（提案称每个只跑 1 条合成样本，SB7 触发前复核）。
- 可借鉴的方法：动态增长语料与过期索引对照（Stale-Index Arm）、Closed-Book 记忆底线、证据有据性、分层抽样、bootstrap 区间与配对检验、确定性指标优先的 Judge 校准、含建库成本的生命周期总成本。
- 不可直接照搬：harness 进程内 `import sirchmunk`，违反本项目 sidecar 隔离红线（03 规格第 4 章，`scripts/check_redlines.py`）；官方基线远弱于本项目生产 Hybrid（§1.3 #1）；单一英文纯文本语料；正式协议只跑 DEEP；上游版本与本机不同（§1.3 #2）。
- 提案中引用的官方实测数字（如 `G_500` 上 ClosedBook EM 0.355、ReAct 单题 75.2 s / 32.2K token、全量 36.6 小时）本次未逐项复核，本规格不依赖这些数字。

#### 1.5.2 本项目 Sirchmunk 既有实测

- SX0.4（2026-10-13，`scripts/sirchmunk/sx04_baseline_results.md`，10 题 × 3 轮，复用关闭、每轮冷启动）：FAST 命中 13/30（多跳 0/6），耗时中位 3.5–11.5 s，token 中位 16.5K–41.1K；DEEP 23/30（多跳 3/6），耗时中位 5.7–19.2 s，token 中位 12.5K–95.0K。DEEP Q6 走 DocQA 直析，`llm_call_count=0` / token 0（遥测漏记，05 规格 SX1 `zero_llm_path` 口径）。
- 题目只覆盖仓库自身 `.py` / `.md`（`tests/fixtures/agentic/golden_questions.json` 6 题 + `golden_questions_docs.json` 4 题），无 Hybrid 对照，无中文、PDF、表格、负样本。
- 门控 e2e（`test_agentic_mcp.py`、`test_chat_agentic_real_integration.py`、`test_mode_router_real_integration.py`）只做连通性与结构冒烟；`QA_TEST_PLAN.md` 无 Agentic 用例。

#### 1.5.3 Chat 同源链路

- Hybrid：`HybridChatRetriever(QueryService)`（`chat_retrievers.py:59,232`）；`QueryService` = `HybridSearch` + 可选 `Reranker`，`rerank_enabled=False` 即不精排（`query_service.py:33,87`）。Chat 送入生成的上限是 `chat.max_context_chunks=8`，L1 按 `top_k_final=10` 评。
- Sirchmunk：`AgenticChatRetriever(AgenticSearchTool, mode=FAST|DEEP)`（`chat_retrievers.py:77-215`），返回 `citations` + sidecar `answer` + `llm_call_count` / `total_llm_tokens` / `elapsed_ms`，`results` 为空；ChatEngine 对其答案直通，不调 `AnswerGenerator`。
- 单轮对话不触发查询改写（`engine.py:504` 要求有历史），因此「检索 → `AnswerGenerator`」与 Chat 单轮 hybrid 等价。

---

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| P0 | 前置核验与决策 | 承诺（SB0） | 核验上游行为、隔离方案与金丝雀探针，D2–D4、D6 终裁 |
| P0 | 语料快照与题集 | 承诺（SB1） | 冻结多格式中英文语料与 6 桶分层题集，Suite C 增量集 |
| P0 | 隔离摄取与一致性 | 承诺（SB2） | 语料摄取到隔离存储，两侧文件集合完全一致，建库成本落盘 |
| P0 | 运行器与离线单测 | 承诺（SB3） | 对照组装配、L1 / L2 指标、统计、盲审、遥测，离线单测全绿 |
| P1 | Suite A 实测 | 承诺（SB4，D5 预算确认后） | 精召与问答质量的逐桶对照，带区间与预注册检验 |
| P2 | Suite D 性能与规模 | 门控（SB5，SB4 后 + D5） | 延迟分位、规模斜率、并发排队、超时梯度 |
| P2 | Suite C 新鲜度与 TCO | 门控（SB6，SB4 后 + D5） | Stale-Index 召回跌落、重摄取恢复耗时、盈亏平衡查询量 $Q^*$ |
| P3 | Suite B HotpotQA 锚点 | 门控（SB7，用户显式批准外部数据与预算） | 公开多跳基准上的外部可复现对照 |
| P0 | 结论归档 | 承诺（SB8） | 分析报告、选档建议、后续裁决 |

### 2.2 Out of Scope

- **不运行官方 `benchmarks/` 框架代码**：进程内 `import sirchmunk` 违反隔离红线；只借鉴方法、复用题目与语料。
- **不把外部数据集或私有文档提交进 git**：语料、逐题明细、原始响应只落 gitignored `cache/benchmarks/`。
- **不改 `src/` 检索算法、`config/settings.yaml` 默认值，不把第三路接入 Chat / MCP**：避免边测边调参污染基线；第三路接线与 `fallback` 阈值校准归 [agentic-third-route-chat-webui_backlog.md](../backlog/agentic-third-route-chat-webui_backlog.md)（AT）。
- **不改 `EvalRunner` / `EvaluationService` / `scripts/evaluate.py` / Web UI Evaluation 页面**：是否回流由 SB8 裁决，另起提案。
- **不把真实模型 / 真实 sidecar 评测加入默认 `pytest tests`**：CI 保持离线确定性。
- **不重跑编译（SX3.2）与知识演化（KE2）实验**：复用与演化保持关闭，只测冷态检索。
- **不修上游缺陷**：DEEP 对 PDF snippet 恒空、SX5.3 流式线程泄漏均按「不改上游」红线处理，只在报告中归因。
- **不使用 `tests/fixtures/golden_test_set.json`、`tests/fixtures/agentic/golden_questions*.json`、`tests/fixtures/mode_router/labeled_set.jsonl` 作题源或调参**（03 规格 S2.2 纪律）；这些文件保持原样。

---

## 3. 技术选型与模块设计

### 3.1 运行架构

```
scripts/benchmark_sirchmunk_vs_hybrid.py（主 venv；RAG_BENCHMARK_LIVE=1 才触网）
  ├─ 配置：load_settings() → 进程内覆盖（D2）：隔离存储路径、allowed_roots=[快照根]、agentic_search.enabled
  ├─ 对照组（§3.2）
  │   ├─ Closed-Book ────────── 主 llm 直接回答
  │   ├─ Hybrid-NoRerank ────── HybridChatRetriever(QueryService(rerank_enabled=False)) → AnswerGenerator
  │   ├─ Hybrid-Prod ────────── HybridChatRetriever(QueryService())                     → AnswerGenerator
  │   ├─ Sirchmunk-FAST ─────── AgenticChatRetriever(AgenticSearchTool, mode="FAST")   → sidecar answer 直通
  │   ├─ Sirchmunk-DEEP ─────── AgenticChatRetriever(AgenticSearchTool, mode="DEEP")   → sidecar answer 直通
  │   └─ （可选）rg-baseline ── scripts/sirchmunk/rg_baseline.py 口径，只评 L1
  │                                    │ HTTP + Bearer（127.0.0.1:8584，同步端点）
  │                                    ▼
  │                        .venv-sirchmunk sidecar（b314e11，复用 / 演化关闭）
  ├─ 指标：L1 检索层 / L2 问答层（§3.5）；统计（§3.6）；盲审导出与回收（D4）
  └─ 输出：cache/benchmarks/sb/<run_id>/（JSONL 明细 + 汇总 Markdown + 配置快照 + 盲审表）
```

红线：主 venv 零 `import sirchmunk`，Sirchmunk 只经 `SirchmunkHttpBackend` HTTP 调用；评测走同步 `POST /api/v1/search`，不走 SSE（规避 SX5.3 线程泄漏）；sidecar 单进程，Suite A 查询严格串行。

### 3.2 对照组

| 对照组 | 装配 | L1 | L2 | 备注 |
|--------|------|----|----|------|
| Closed-Book | 主 `llm`，无检索，同一答案模板去掉上下文 | — | ✓ | 记忆底线，用于计算各组净增益 ΔAcc |
| Hybrid-NoRerank | `QueryService(rerank_enabled=False)` | ✓ | ✓ | 精排消融 |
| Hybrid-Prod | `QueryService()`（生产默认） | ✓ | ✓ | 主基线 |
| Sirchmunk-FAST | `AgenticChatRetriever(mode="FAST")` + collection 定界 | ✓ | ✓ | sidecar 生成答案 |
| Sirchmunk-DEEP | `AgenticChatRetriever(mode="DEEP")` + collection 定界，`allow_deep=true` | ✓ | ✓ | 同上；DocQA 0 token 单独标记 |
| rg-baseline（可选） | 复用 `rg_baseline.py` 的关键词抽取与排序口径 | ✓ | — | G0 先例：裸 rg 曾严格优于 sidecar |
| Hybrid+Agentic / Auto（可选） | 依赖 AT 校准阈值与 MR 路由，未就绪则不跑 | ✓ | ✓ | 回填 MR 台账 #1 |

D3 选 b 时增加 `Hybrid-Prod@sidecar-model`：同一检索结果改用 sidecar 同款模型生成，分离「检索差异」与「生成模型差异」。

### 3.3 隔离与公平性

1. **存储隔离**：评测摄取写入 `cache/benchmarks/sb/stores/<snapshot_id>/`，不写生产 `data/db/`。SB0 实测结论（2026-12-05 金丝雀探针）：机制① + **评测专用 sidecar 实例**双管齐下——① `RAG_PROJECT_ROOT` 指向隔离根（16 规格 RA 锚点）隔离客户端全部相对数据路径与 collection 定界解析，进程内覆盖 `agentic_search.allowed_roots` 到快照目录（勘误 #8 修复路径）；② sidecar 进程自己的 `.cache/`（spec 编译缓存、knowledge_clusters.parquet、chat_history.db、audit.log）锚在其 `SIRCHMUNK_WORK_PATH`，共享实例会写进生产 `data/db/sirchmunk/`（探针实证），故 SB2/SB4 起评测一律用独立 sidecar 实例（独立端口 + `SIRCHMUNK_WORK_PATH` 指向隔离目录，与客户端同源 token），探针实证该实例全部落盘均进隔离目录。验收：全流程前后生产 `data/db/` 下文件哈希不变（探针实证 `data/db/sirchmunk` 前后哈希一致）。
2. **语料一致**：语料快照放在隔离根下，摄取进专用 collection `sb_<snapshot_id>`；Sirchmunk 经同一 collection 定界（18 规格 AC1，从隔离摄取历史推导）。评测前断言：Hybrid 侧 Chroma / BM25 的 `source_path` 集合 = 定界 `paths` 集合 = 快照清单，不一致即中止。
3. **白名单**：进程内把 `agentic_search.allowed_roots` 覆盖为快照根，不改 `config/settings.yaml`；`denied_substrings` 保持默认（快照路径不得含 `.env` / `.git` / `data/db`）。
4. **金丝雀探针（SB0）**：在快照中放一个含唯一标记串的文件，FAST 与 DEEP 都必须命中，用于确认 sidecar 的 rg / rga 不会因 `.gitignore` 跳过隔离目录；不命中则把快照移到仓库外目录再测。
5. **来源归一**：两侧证据统一映射为相对快照根的 `source_path`（避免 basename 碰撞）。Hybrid 按 chunk 排序后首次出现去重；Sirchmunk 按 `citations` 顺序去重。
6. **题面与泄题**：题集文件、参考答案、历史结果不得位于快照根内（`compare.py` 的 `exclude_patterns` 先例）。
7. **极短查询**：Sirchmunk 对问候类极短输入会短路，题面最短长度在 SB1 schema 中校验。

### 3.4 测试集

| 套件 | 构成 | 目的 |
|------|------|------|
| **A：静态精召与问答** | 30–60 份中英多格式文档（`.md` / `.pdf` / `.docx` / `.xlsx` / `.py`，覆盖表格、代码、长文档）；6 桶每桶 12 题共 72 题：`exact_identifier`、`semantic_paraphrase`、`cross_lingual`、`multihop_cross_doc`、`long_doc_table_locate`、`unanswerable_negative` | 逐桶比较精确度、召回、排序、多跳完整度、问答正确率与拒答 |
| **C（门控）：新鲜度与 TCO** | 增量 `D0 → D1`：新增 10 份 + 修改 5 份，配 20 道只能由 D1 内容回答的题 `ΔQ` | Stale-Index 召回跌落、重摄取恢复耗时、$Q^*$ |
| **D（门控）：性能与规模** | 10 / 50 / 200 文件两组（纯文本组 vs PDF / DOCX 组）、冷 / 热态、并发 1 / 2 / 4、DEEP `timeout_s` 30 / 60 / 90 | 延迟分位、规模斜率、并发排队、超时与成本边界 |
| **B（门控）：HotpotQA** | 官方 `fullwiki` validation 分层子集 50–125 题，题目与语料按官方清单准备（文件名与可用性 SB7 触发前核实） | 公开可复现的多跳外部锚点 |

每题 schema：`id`、`bucket`、`lang`、`question`、`expected_sources`（相对快照根）、`evidence_anchors`（关键句或数值，可子串校验）、`reference_answer`、`answerable`、`source_format`。题集由用户逐条确认后冻结，冻结后不改（DEV_SPEC 4.3 评估纪律与 03 规格 S2.2）。

### 3.5 指标口径

| 层 | 指标 | 口径 |
|----|------|------|
| L1 精确度与排序 | Doc Precision@K（K=1/3/5）、MRR、NDCG@5 | 去重后的 `source_path` 序列；Precision@K 分母固定为 K，另报实际返回条数 |
| L1 召回与证据 | Doc Recall@K（K=3/5/10）、All-Supporting Recall@K、Evidence Anchor Coverage | All-Supporting 要求多跳题全部目标文档同时进入前 K；Anchor Coverage 检查返回片段是否真的包含锚点 |
| L1 Sirchmunk 口径 | A1 = `evidences`；A2 = `evidences ∪ source_files`（追加在后） | 两个口径分开报告；PDF 题因 DEEP snippet 恒空（§1.3 #9）只在 A2 下有意义，Anchor Coverage 对其单列 |
| L2 问答 | Normalized EM / Token-F1、Judge Accuracy、ΔAcc vs Closed-Book、Grounded Accuracy、拒答准确率、误引用率 | 确定性指标优先；Judge 置信度不足或解析失败标 `indeterminate`，不计 0 分，单列条数；Grounded = 答对且引用中至少一条含锚点 |
| 成本与延迟 | 端到端与分阶段耗时 P50 / P95 / P99、LLM 调用数与 token、超时率、DocQA 0-token 率 | Hybrid 从 trace 分阶段（含查询 embedding、精排、生成）；Sirchmunk 记 HTTP 往返与 sidecar telemetry；`time.perf_counter()` 计时，与墙钟差值超阈值标「睡眠疑似」（`compare.py` 先例） |

`unanswerable_negative` 桶不计 L1，只计拒答准确率与误引用率。

### 3.6 统计方法

- **二值化**：每题每组的「正确」先按单轮判定；非确定性组（任何含 LLM 的 L2，以及 Sirchmunk 的 L1）每题跑 3 轮，以多数（≥ 2/3）作为该题的二值结果进入 McNemar，同时报告每轮均值 ± 标准差与三轮一致率。
- **区间**：每个指标报 bootstrap 95% CI（按题重采样 1000 次，固定 seed）；两组之差报配对 bootstrap 差值 CI。
- **预注册检验**：只对 6 个比较做 McNemar 并做 Holm 校正——{Hybrid-Prod vs FAST、Hybrid-Prod vs DEEP、FAST vs DEEP} × {L1 All-Supporting Recall@5、L2 Judge Accuracy}。分桶结果只作描述性报告（每桶 12 题，检验力不足），不做逐桶显著性结论。
- **效应量**：两比例差同时报 Cohen's h。

### 3.7 运行协议

- Sirchmunk：复用与演化关闭（`.env-sirchmunk` 中 `SIRCHMUNK_ENABLE_CLUSTER_REUSE=false`），每轮前清空 `${SIRCHMUNK_WORK_PATH}/.cache/knowledge/` 并重启 sidecar（SX0.4 冷启动协议，`baseline_round.sh` 先例）；启动日志回显上游 commit。
- Hybrid：检索确定，首轮结果缓存，第二轮对 10% 题目重跑断言结果一致；L2 生成每轮真实调用。
- 超时：Suite A 用生产 `timeout_s=30`，超时计为失败并单列；梯度只在 Suite D 探索。
- 防睡眠：长跑用 `caffeinate -i`。
- 每次运行在 `cache/benchmarks/sb/<run_id>/` 落：配置快照及 SHA256、git commit、sidecar 上游 commit 与 `LLM_MODEL_NAME`、主 `llm.model`、Judge 模型、语料与题集清单 SHA256。密钥不落盘。

### 3.8 成本预估与预算门

按 SX0.4 实测单次均值外推（真实语料更大时可能偏高，SB1 后以实测体量回填）：

| 项 | 估算 |
|----|------|
| Sirchmunk-FAST，72 题 × 3 轮 | 216 × 33.6K ≈ 7.3M token |
| Sirchmunk-DEEP，72 题 × 3 轮 | 216 × 45.8K ≈ 9.9M token |
| Hybrid 两组 L2 + Closed-Book，各 3 轮 | 约 2M token（8 个 chunk 上下文约 6K token/次） |
| Judge（5 组 × 72 题 × 3 轮） | 约 2M token |
| **SB4 合计** | **约 2,100 万 token**；查询 embedding 另计 |

SB5 / SB6 / SB7 各自在触发前单独估算并经 D5 确认。

### 3.9 复用的既有资产

| 资产 | 复用方式 |
|------|----------|
| `scripts/sirchmunk/compare.py` | telemetry 解析（经主项目 `parse_search_context`）、睡眠检测、`exclude_patterns` 泄题排除 |
| `scripts/sirchmunk/aggregate_rounds.py`、`latency_report.py` | 多轮聚合与延迟分位 |
| `scripts/sirchmunk/rg_baseline.py` | 可选 rg-baseline 对照组 |
| `scripts/sirchmunk/corpus_snapshot.sh` | 不可变语料快照（KE0） |
| `scripts/sirchmunk/ke2_experiment.py` | 成对 bootstrap 区间实现参考 |
| `scripts/sirchmunk/baseline_round.sh` | 冷启动轮次协议 |
| LB 规格 LB2 / LB3 | 统计、盲审映射、配置快照为两份规格的共性纯函数：先落地的一方放进共享模块（建议 `scripts/benchmark_common.py`），后落地方 import 复用，不复制实现 |

### 3.10 已知代价与风险

| # | 风险 | 影响 | 处置 |
|---|------|------|------|
| R1 | 两侧生成模型不同 | L2 差异混入模型差异 | D3 |
| R2 | DEEP 对 PDF snippet 恒空 | PDF 题 L1 被系统性压低 | A1 / A2 双口径 + PDF 单列（§3.5） |
| R3 | DocQA 直析遥测漏记 token | DEEP 成本被低估 | 标记 `zero_llm_path`，成本表单列并注明下界 |
| R4 | 多 PDF 时 DEEP 超过 30 s | 失败率上升 | Suite A 记为失败并单列；Suite D 探梯度 |
| R5 | 题集偏向某一侧（如对着 chunk 写题偏 BM25） | 结论偏差 | 出题者不看任一侧检索结果；6 桶均衡；RMU0 先例记录出题偏差 |
| R6 | 每桶 12 题检验力低 | 分桶结论不稳 | 分桶只描述，检验只做 6 个预注册比较（§3.6） |
| R7 | 隔离失败污染生产库 | 用户数据受损 | SB2 前后哈希断言 |
| R8 | Judge 偏向某组 | L2 偏差 | 盲审去标识（统一引用格式、去掉模式名与位置头差异）、不同家族 Judge、人工抽检 |

### 3.11 选型理由

1. **独立脚本 vs 改造 `EvalRunner`**：改造会改变既有测试语义（`test_eval_runner.py`、`test_evaluate_modes.py`），且 Web UI Evaluation 依赖其行为；独立脚本可在拿到结论后再决定是否回流。
2. **Chat 同源入口 vs 直接调用 `HybridSearch` / `SirchmunkHttpBackend`**：直接调用会漏掉精排、PathGuard 过滤与 collection 定界，测到的不是用户实际得到的结果。
3. **自建题集 vs 只用 HotpotQA**：HotpotQA 只有英文纯文本，覆盖不了本项目的中文、PDF、表格与代码场景；放在 SB7 作为外部锚点。

---

## 4. 测试方案

- **离线确定性测试（进 `pytest tests`）**：新增 `tests/unit/test_benchmark_sirchmunk_vs_hybrid.py`（文件名 SB3 定稿），覆盖：来源归一与去重排序、L1 全部指标（含 A1 / A2 口径与 PDF 单列）、L2 规范化匹配与拒答判定、`indeterminate` 隔离、三轮多数二值化、bootstrap 与配对 McNemar（固定 seed 的已知答案用例）、Holm 校正、盲审去标识与还原、$Q^*$ 拟合、题集 schema 校验、语料一致性断言、配置快照不含密钥、主流程编排（注入 fake `QueryService` / `AgenticSearchTool` / `AnswerGenerator` / Judge，`httpx.MockTransport` 模拟 sidecar）。零网络、零真实模型、零外部语料。
- **门控真实运行**：`RAG_BENCHMARK_LIVE=1` 且 `RAG_AGENTIC_INTEGRATION=1` 才触网；需本机 sidecar 已启动（`.venv-sirchmunk`，`127.0.0.1:8584` + Bearer）与有效密钥。门控运行不进 CI。
- **红线与结构**：`scripts/check_redlines.py` 0 违规（主 venv 零 `import sirchmunk`）；本规格受 `tests/unit/test_spec_structure.py` 约束；docs 链接受 `tests/unit/test_docs_links.py` 约束。
- **既有测试语义（不得破坏）**：`tests/unit/test_agentic_*.py`、`test_hybrid_agentic_route.py`、`test_query_agentic.py`、`test_evaluate_modes.py`、`test_evaluate_entry.py`、`test_eval_runner.py`、`test_evaluation_service.py`、`test_sirchmunk_compare_script.py`、`test_check_redlines.py`、`test_docs_links.py` 零回归；`tests/fixtures/golden_test_set.json` 与 `tests/fixtures/agentic/` 保持原样；全量禁网套件保持全绿（AGENTS.md 当前基线 3012 passed / 23 skipped / 1 xfailed）。

---

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| SB0 | 前置核验与决策 | 在 `b314e11` 源码确认 FAST 读取上限、DEEP `top_k_files` 语义与 DocQA 触发条件并记入 §5.1；选定存储隔离机制（§3.3 第 1 条）并演示生产 `data/db/` 哈希不变；金丝雀探针 FAST / DEEP 均命中；D2、D3、D4、D6 由用户终裁并回填 §1.4 | 已完成（2026-12-05：金丝雀探针 FAST / DEEP 均命中且隔离机制实证通过，`scripts/benchmark_canary_probe.py`；D2–D4、D6 已终裁回填 §1.4） |
| SB1 | 语料快照与题集构建 | 快照清单含 SHA256、格式与语言分布；Suite A 72 题（6 桶 × 12）与 Suite C `ΔQ` 20 题按 §3.4 schema 落盘于 `cache/benchmarks/sb/`，schema 校验通过，与 §2.2 列出的既有题集无重叠；用户逐条确认后冻结；§3.8 按实测体量回填 | 已完成（2026-12-05：快照 `sb1-public-20261205` v2（31 个 D0 文件 / 1.34 MB，`.py`/`.yaml` 以代码围栏孪生入集，勘误 #18）；72 + 20 题经校验器全绿后 **v2 冻结**（8 题 `expected_sources` 加 `.md` 后缀，题面 / 锚点 / 参考答案逐字未动，`freeze_manifest.json` version=2）） |
| SB2 | 隔离摄取与一致性校验 | 快照摄取到隔离存储与 collection `sb_<snapshot_id>`；一致性断言（Hybrid 文件集 = 定界 `paths` = 快照清单）通过；建库耗时、embedding token、摄取 LLM token（D2 为 b 时）、`index_bytes / raw_bytes` 落盘；生产 `data/db/` 前后哈希一致 | 已完成（2026-12-05：D0 31 文件 → collection `sb_sb1-public-20261205`，Chroma 1503 chunks / BM25 1481 docs，三方一致性断言通过；生产 `data/db` 前后聚合哈希一致（272 文件）；报告 `cache/benchmarks/sb/sb1-public-20261205/sb2_ingest_report.json`） |
| SB3 | 运行器 `scripts/benchmark_sirchmunk_vs_hybrid.py` + 离线单测 | §3.2 对照组经 Chat 同源入口装配；§3.5 指标、§3.6 统计、D4 盲审导出 / 回收、§3.7 运行记录实现；§4 离线单测全绿并进 `pytest tests`；`check_redlines.py` 0 违规；全量禁网套件全绿 | 已完成（2026-12-05：53 例离线单测全绿、`check_redlines.py` 0 违规、全量禁网 3619 passed / 38 skipped / 1 xfailed） |
| SB4 | Suite A 实测（D5 确认后） | 72 题 × 全部必跑组按 §3.7 跑完；L1 / L2 指标、CI、6 个预注册检验 p 值（Holm 后）全部有数；人工抽检 ≥ 15% 样本并报一致率；明细与汇总落 `cache/benchmarks/sb/<run_id>/` | 已完成（2026-12-06：72×5×3=1080 运行单元全绿 0 error（run-id `sb4-suite-a`，历经 1 次网络中断、3 轮 `--resume` 幂等补跑）；L1 + CI + 6 预注册检验全数（§5.1）；D4 盲判 900/900（glm-5.3-Flash-2，0 失败 0 indeterminate）后置回填重算 summary；**人工抽检 135/135 条（恰 15%），一致率 0.9481 ≥ 0.85 门槛，L2 正式采信**） |
| SB5（门控） | Suite D 性能、规模与并发 | 触发条件：SB4 完成且 D5 确认。10 / 50 / 200 文件两组的冷热 P50 / P95 / P99、规模斜率、并发 1 / 2 / 4 的排队延迟与吞吐、DEEP 超时梯度下的超时率与 token 落盘 | 已完成（2026-12-06：run-id `sb5-suite-d` + `sb5-suite-d2`；6 快照确定性构建、6/6 摄取三方一致性、延迟 12 格 0 error、并发 120 请求 0 error、DEEP 超时梯度重跑后 45/45 全绿 0 超时（§5.1）；生产 `data/db` 哈希前后不变） |
| SB6（门控） | Suite C 新鲜度与 TCO | 触发条件：SB4 完成且 D5 确认。`Hybrid-Stale` / `Hybrid-Reindexed` / FAST / DEEP 在 `ΔQ` 上的召回与正确率、增量重摄取耗时、$Q \in \{1, 10, 50, 100, 500, 1000\}$ 的总耗时与总 token 曲线及 $Q^*$ 落盘 | 门控未触发（用户裁决：规格冻结不执行，移入 [sirchmunk-hybrid-benchmark-followups_backlog.md](../backlog/sirchmunk-hybrid-benchmark-followups_backlog.md)） |
| SB7（门控） | Suite B HotpotQA 外部锚点 | 触发条件：用户显式批准外部数据准备与预算。按固定 commit 复核官方题目与语料清单；输出 EM / F1、supporting fact 召回、有据率与 McNemar；官方数字只作旁证 | 门控未触发（用户裁决：规格冻结不执行，移入 [sirchmunk-hybrid-benchmark-followups_backlog.md](../backlog/sirchmunk-hybrid-benchmark-followups_backlog.md)） |
| SB8 | 结论归档与后续裁决 | `docs/analysis/` 新增对比分析报告（逐桶差异矩阵、延迟与成本、已知缺陷归因、选档建议，仅含聚合指标与脱敏案例）并登记 MOC；`USAGE_GUIDE` 选档建议更新；裁决 MR 台账 #1 是否关闭、指标是否回流 `evaluate.py`（回流另起提案）；`test_docs_links.py` 全绿 | 已完成（2026-12-06：[SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)；裁决 = MR 台账 #1 更新不关闭、指标暂不回流；规格同日冻结，SB6/SB7 门控未触发移入 [sirchmunk-hybrid-benchmark-followups_backlog.md](../backlog/sirchmunk-hybrid-benchmark-followups_backlog.md)） |

> 进度备注：交付后在各任务下回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 并更新 MOC.md。

### 5.1 进度备注

- 2026-12-04：立项（v0.1）。SB0 待启动。
- 2026-12-05：SB0 源码核验完成（上游 checkout `/Job-Search/sirchmunk` @ `b314e11` 实证）：
  - **FAST 上限勘误**：`_FAST_MAX_EVIDENCE_CHARS = 40_000`（`search.py:3575`）是 FAST 单次检索的**证据总字符预算**，不是单文件上限；工具单文件读上限为 `FileReadTool(max_chars_per_file=30_000)`（`search.py:2120`），`_FAST_SMALL_FILE_THRESHOLD = 100_000` 以下整读。原提案「单文件 ≤40k 字符」按此更正。
  - **DEEP `top_k_files`**：默认 5（`search.py:2305`），语义为证据提取 / 文件选择的最大文件数（无 LLM 贪婪路径在 `top_k_files` 处早期终止，`search.py:2340`），不是检索候选总数上限。
  - **DocQA 触发条件**（`_try_direct_doc_analysis`，`search.py:3313`）：paths 内存在可加载文档（扩展名 + 单文件大小门控，`doc_qa.py:100` 起的 `collect_doc_files`）→ LLM 意图分类判定为整文档操作（summarize / summary / extract 走分块摘要）→ 且不被计算 / 比较类正则排除（ratio / growth rate / calculate / which best 等，`search.py:3341`）。直析绕过关键词 / dir-scan / 证据管线，故该类题 `evidences` 为空，L1 只在 A2 口径下有意义；题集设计须把「总结 / 提取类」题面单独标注（影响 §3.4 Suite A 分桶口径，SB1 落实）。
  - **隔离机制①（`RAG_PROJECT_ROOT`）核验可行**：`resolve_project_root()` 调用期读环境变量（`project_root.py:31`），RA D2-b 全量相对数据路径与 AC collection 相对 `source_path` 解析均经 `resolve_data_path`；注意 `load_settings()` 缺省配置路径同样按项目根锚定（`settings.py:1475`），重定向后必须**显式传配置路径**（或向隔离根放置配置副本）。选定机制①，SB2 以「生产 `data/db/` 前后哈希不变」为验收。
  - 金丝雀探针（rg / rga 是否跳过 `.gitignore` 目录）需 live sidecar，待 SB1 语料就绪后随 `RAG_AGENTIC_INTEGRATION` 门控冒烟执行。
  - D2 / D3 / D4 / D6 已提交用户终裁（结论回填 §1.4）。
- 2026-12-05（下午）：D2 / D3 / D4 用户终裁回填 §1.4（仓库默认值 / 对齐同一模型 / OpenCode GLM）。用户追问官方 benchmark 语料可用性，核验结论：
  - **官方 `benchmarks/` 不附带任何语料数据**，只跟踪协议、代码与 `.env` 模板；连生成的 golden-set artifact 都被移出 git 跟踪（commit `3c95e617`）。数据全部由使用者自备：HotpotQA fullwiki 数据集（validation 总体 7,405 题）经 `HOTPOT_DATASET_DIR` 配置；raw wiki 模式需自备 `enwiki-20171001-pages-meta-current-withlinks-abstracts` dump（15,517 shards）；freshness / update-readiness 的增量目录同为用户自备路径。
  - `--context-corpus-mode sample` 会把 parquet 的 context 字段物化成 `.txt` 作 smoke 语料，但 academic validator 将 `sample_context_corpus` / `evaluation_set_context_index` 定为 error，论文口径无效；官方协议因此强制 raw wiki / 动态 `G_n/D_n` 快照。
  - **对 SB 的影响**：Suite A（中文 / 多格式 / 表格 / 代码）官方无可复用语料，D6-a「公开语料自建」路径不变；Suite B（SB7）的题目与语料同样须自行下载（这正是其「用户显式批准外部数据准备与预算」门控的原因），可复用的是官方协议资产（冻结 sample-ID + checksum、分层抽样、`corpus_index.py` 语料同步门思路）。
  - **勘误 #1 再更正**：本地 `b314e11` checkout 实证 `benchmarks/baselines/hybrid_rag.py` 存在 `HybridRAGBaseline`，默认 `dense_backend="hash"`——原提案该条表述属实，立项复核漏检，§1.3 #1 已改写（结论不变：hash 随机投影基线不可与生产 Hybrid 对照）。
- 2026-12-05（晚）：SB3 交付（Fix-Rounds 1）。运行器 `scripts/benchmark_sirchmunk_vs_hybrid.py` 落地：对照组经 Chat 同源入口装配（Sirchmunk 组与 `build_chat_retrievers` 同参构造 `AgenticSearchTool`，解析层取完整 `structuredContent` 以获得 A2 口径 `evidence_files`）；L1 全指标 + A1/A2 双口径、L2 确定性指标与 Judge 注入（`indeterminate` 不计 0 分单列）、三轮多数二值化、bootstrap CI（固定 seed）、6 个预注册比较的精确 McNemar + Holm + Cohen's h、D4 盲审导出 / 映射回收（复用 LB `blind_assign`）、配置快照白名单（密钥不落盘）、`RAG_BENCHMARK_LIVE` 门控 + `--dry-run` fake 全链路。测试 `tests/unit/test_benchmark_sirchmunk_vs_hybrid.py` 53 例全绿；全量禁网套件 3619 passed / 38 skipped / 1 xfailed。SB0 余项：金丝雀探针（live sidecar）与 D6 终裁。
- 2026-12-05（夜）：**SB0 收口**。D6 用户终裁 = a（只用公开语料）；金丝雀探针 `scripts/benchmark_canary_probe.py` 实测（快照 `cache/benchmarks/sb/stores/sb0-canary/`，标记文件 `canary_note.md`，唯一标记 `SB0-CANARY-20261205-K7QXZ2`）：
  - **命中判据通过**：FAST 2.8s / 2423 tokens、DEEP 3.9s / 3608 tokens，A1/A2 来源均唯一指向标记文件，答案内容正确（飞行编号 42、雷克雅未克）→ sidecar 的 rg / rga **不会**因 `.gitignore` 跳过 `cache/` 下的隔离目录（勘误 #8 疑虑排除，快照可留在仓库内）。
  - **隔离机制实证**：共享 sidecar（8584）会把 spec 编译缓存与 knowledge parquet 写进生产 `data/db/sirchmunk/`（实测复现）；改用独立实例（8595 端口 + `SIRCHMUNK_WORK_PATH` 指向隔离目录 + 与客户端同源 token）后，全部落盘（spec 缓存 / knowledge / chat_history / audit）均进隔离目录，生产 `data/db/sirchmunk` 前后聚合哈希一致（37 文件），探针运行前后 SB 工作树 `data/db` 指纹不变。§3.3 机制①已按此扩展。
  - **运维口径**：sidecar 强制 Bearer（无 token → 500 包裹 401），token 取 `scripts/sirchmunk/.env-sirchmunk`（客户端 `load_settings` 的 `${SIRCHMUNK_API_TOKEN}` 同源解析）；后台常驻进程须经环境显式拉起，随会话 shell 退出会被回收。
- 2026-12-05（夜，续）：**SB1 草案完成（待用户冻结）**。语料快照 `cache/benchmarks/sb/stores/sb1-public-20261205/` 由 `scripts/benchmark_build_sb_corpus.py` 确定性生成：`repo/`（17 份仓库文档 + 6 份源码 + 配置样例，含长规格与表格）、`samples/`（自建中英文 md ×4、xlsx 比价表（供应商 / 缓存指标两工作表）、docx 手册（textutil）、pdf 外勤手册（cupsfilter））、`d1_delta/`（SB6 门控的 Suite C 增量：10 新增 + 5 修改副本，D0 摄取时排除）。manifest.json 逐文件 SHA256；D0 = 31 文件 / 1,367,880 B ≈ 1.34 MB。
  - 题集草案：`cache/benchmarks/sb/questions/sb1_suite_a_draft.jsonl`（72 题，6 桶 × 12）+ `sb1_suite_c_dq_draft.jsonl`（ΔQ 20 题，`suite: "C"` 标注，expected_sources 全部含 `d1_delta/` 路径保证 D1-only）。`scripts/benchmark_validate_sb_questions.py` 校验全绿：schema / id 唯一 / 与既有 fixtures 题面零重叠 / 锚点逐题在快照源文件中子串实证（docx / pdf 经 MarkItDown 抽取）/ 桶计数 / ΔQ 的 D1-only 约束。DocQA 直析类题面（总结 / 提取）本卷未使用——A 卷全部为定位 / 比对 / 计算类问法，规避 R2/R3 双重口径（§1.3 #9）。
  - §3.8 回填：D0 语料 1.34 MB（31 文件），远小于 SX0.4 实测语料，FAST / DEEP 单次 token 均值预计低于外推值（40K 字符证据预算内多为单文件命中），SB4 后以实测回填成本表。
- 2026-12-05（夜，续二）：**SB1 v2 冻结 + SB2 完成**。
  - **两个实测发现（§1.3 勘误 #18 / #19）**：① 摄取管线不支持 `.py` / `.yaml`（双登记约束未注册）→ 语料以「代码围栏孪生 `.md`」入集，8 道题 `expected_sources` 机械加 `.md` 后缀，用户确认后 **v2 重新冻结**（题面 / 锚点 / 参考答案逐字未动）；② 正文散文提到占位符语法即触发 chunker 派发空 `images` 列表、Chroma 拒收 → **产品缺陷**，`_chroma_safe_value` 一行修复 + `tests/unit/test_chroma_store_metadata.py` 8 例（合计 33 例含既有 roundtrip 全绿）。
  - **SB2 实测**：D0 31 文件 → 隔离 collection `sb_sb1-public-20261205`（`RAG_PROJECT_ROOT` 锚定快照 store，配置副本内 `vector_store.collection` 指到评测 collection——chroma 集合名来自 `vs_config.collection`，`pipeline.run(collection=…)` 只作用于摄取历史 / agentic 定界）。一致性断言：Hybrid（Chroma metadata `source_path`）= 定界 `paths`（AC1 resolver × 摄取历史）= manifest，**三方完全一致**。建库：Chroma 1503 chunks / BM25 1481 docs（22 个空 chunk 不进倒排），耗时 384 s（含 1 次瞬时 SSL 断连重试，幂等补摄 1 文件）+ 增量复核 103 s；`index_bytes` 74.2 MB / `raw_bytes` 1.37 MB（≈ 54×）。生产 `data/db` 全程前后聚合哈希一致（272 文件，`9e03b1b9…`）。embedding token 客户端不可见（OpenCode 端点计费），报告记录下界估算口径。
- 2026-12-06：**SB4 实测收口（run-id `sb4-suite-a`）**。72 题 × 5 组 × 3 轮 = 1080 运行单元，360/360 pair 全绿 0 error；首轮 1h48m，其间一次 LLM 端点中断产生 48 个 error 单元，经三轮 `--resume` 幂等补跑清零（期间加固：逐题容错 + 1 次重试、逐条 flush 落盘、`--resume` 只跳过成功记录重跑 error、合并 last-wins 去重防计数虚增；judge 侧续跑判重键含 `question_id`）。关键实测（`summary.json`，CI 为 per-question bootstrap 95%）：
  - **L1（A2 口径）**：Hybrid-Prod recall@5 0.743 / MRR 0.703 / p@1 0.667（精排把 p@1 从 NoRerank 0.435 提至 0.667）；Hybrid-NoRerank recall@5 0.736 / MRR 0.569；Sirchmunk-FAST recall@5 0.387 / MRR 0.404；Sirchmunk-DEEP recall@5 0.384 / MRR 0.302；anchor_coverage Hybrid 两组 0.750 vs FAST 0.407 / DEEP 0.281。Closed-Book 拒答率 61.1%（L1 恒 0 符合预期）。
  - **成本**：FAST 19,453 tokens/轮、DEEP 14,765 tokens/轮（DEEP 并未换来看得见的召回提升）；Hybrid / Closed-Book 检索侧 token 为 0（生成侧未计）。
  - **预注册统计（Holm 后）**：all_supporting_recall@5 上 Hybrid-Prod 显著优于 FAST（28:1，p_holm<1e-4，h=+0.77）与 DEEP（28:4，p_holm=1e-4，h=+0.69）；FAST vs DEEP 无显著差异（p_holm=1.0）。**judge_accuracy 三组两两均未过 Holm**（Prod vs FAST p_holm=0.20 h=-0.42，方向为 FAST 更高；Prod vs DEEP p_holm=1.0；FAST vs DEEP p_holm=0.37）——Sirchmunk 引用覆盖率低但答案本身常被 judge 判对（其长答案含正确内容而来源定位弱），与 L1 的显著劣势形成互补解读。
  - **D4 后置盲判**：900 条可答题答案（1080 - 不可答桶 180）由 glm-5.3-Flash-2 全部判定（0 失败 0 indeterminate），经 `--judge-scores` 回填重算 summary，judge_accuracy McNemar n=60（12 道不可答题按语义排除）。15% 人工抽检样本 135 条（按 label 均匀分层、固定 seed）已抽取，**D4 ≥0.85 一致率门槛待用户标注后回填**；未过门槛则 L2 指标降级为参考。
  - 工程产物：`scripts/benchmark_judge_blind.py`（盲判 + 去盲合并 + 抽样）、runner `--judge-scores` 后置回填；单测 66 例（runner 60 + judge 6）全绿，redlines 0 违规。SB5/SB6 触发条件（SB4 完成且 D5 确认）已就绪，待用户裁决。
- 2026-12-06（续）：**SB5 Suite D 实测收口（run-id `sb5-suite-d` + `sb5-suite-d2`）**。D5 用户确认（约 5.5M token / ~4h）后执行：
  - **语料**：`scripts/benchmark_build_sb5_corpus.py` 确定性生成 6 快照（`sb5-{text,docx}-{10,50,200}`，固定 10 文件核心含与 SB1 独立的实体钩子 + 确定性 filler ~2.6KB 无探针事实；docx 组经 textutil / cupsfilter 转格式，含 ~1 pdf per 10 filler）。**布局勘误**：原计划共享 `sb5-store` 根 + 6 collection，实测发现 BM25 索引与摄取历史均按项目根单文件落盘、无 collection 作用域（共享根会互相覆盖）→ 回退每快照独立 store 根（SB2 同款），sidecar 单实例服务 6 根（sidecar 的 rg 按 client 提供的绝对路径检索，collection 定界在客户端 AC1）。
  - **摄取**：复用 SB2 脚本（新增 `--sidecar-url`：隔离 config 副本的 `agentic_search.base_url` 补丁到专用 sidecar 8597；`allowed_roots` 补丁为快照根）。6/6 三方一致性断言（Chroma `source_path` = AC1 定界 = manifest）通过：chunks = 10/90/390（text）与 10/162/732（docx）；生产 `data/db` 前后哈希不变。
  - **实测结果**（`cache/benchmarks/sb/sb5-perf/`，单测 19 例全绿）：
    - 冷热延迟（cold = 每 (corpus, side) 全新 backend 首查询）：Hybrid-Prod hot P50 随规模爬升 4.2→7.8s（text 10→200 文件，斜率 17.7 ms/文件）、FAST 稳定 1.2–3.0s（text 斜率 3.0 ms/文件）；冷≈热（Chroma 进程内常驻，无显著冷启动惩罚）。
    - 并发（c=1/2/4；Hybrid-Retrieval 为零 LLM 纯检索侧）：FAST 近线性扩张（text-200：0.36→0.97 rps，P50 膨胀仅 1.30×）；Hybrid 受本地 cross-encoder 精排 CPU 约束，text-200 c=4 P50 9.1s（膨胀 3.27×）——精排是 Hybrid 并发瓶颈，非检索本身。
    - DEEP 超时梯度（`sb5-docx-200`，30/60/90s × 5 探针）：**0% 超时**，P50 8.9–11.8s / ~13K token 每次，生产 `timeout_s=30` 默认档在该规模下余量充足。
  - **偏差与勘误记录**：① SB5 探针（每组 5 题，`sb5_probes_{text,docx}.jsonl`）为延迟测量工具，未走用户冻结流程（D 决议的题集冻结针对 Suite A 质量题集，量级不同）；② §3.7 SX0.4 cold-hook（清 knowledge 缓存 + 重启 sidecar）未接入，理由见 cold 口径定义 + `SIRCHMUNK_ENABLE_CLUSTER_REUSE=false`（knowledge 缓存不参与检索）；③ 上游 sirchmunk `retrieve/confidence.py` `ConfidencePolicy.fuse()` 空决策兜底缺 `supporting_routes` 位置参数，DEEP 低置信路径崩溃（500），首跑 5/45 错误——上游含最新 origin/main 均未修，经用户批准一行修复后重跑超时梯度（`sb5-suite-d2`）45/45 全绿 0 error 0 超时；延迟与并发套件取自首跑（错误仅见于 DEEP 超时路径）。
- 2026-12-06（续，补记）：**D4 人工抽检收口，SB4 全部验收达成**。用户经交互式标注页（`spot_check_135.html`，单选 + localStorage 自动保存 + JSON 导出）完成 135/135 条标注（`spot_check_results.json`），与 glm-5.3-Flash-2 盲判一致率 **128/135 = 0.9481 ≥ 0.85 门槛** → L2 judge 指标正式采信。分歧 7 条：人工严于 judge 3 条（全为 Response-C = Hybrid-NoRerank）、judge 严于人工 4 条（全为多跳题的 Response-A/B），量级不改变任何统计结论（judge_accuracy 组间差异原未过 Holm）。附录：拒答归因（`cache/benchmarks/sb/analyze_refusals.py`）实证拒答主因是检索未命中金标文件（Hybrid-Prod 11 拒答中 9 未命中、NoRerank 7/7 未命中），非格式支持问题（`.py`/`.yaml` 双方同读 `.md` 孪生，Sirchmunk 不依赖向量索引）；FAST 作答的 37 题未命中金标却常被 judge 判对，与「L1 定位弱 / L2 答案质量高」的互补解读一致。SB5/SB6 触发条件已满足，待 D5 再确认与用户裁决。
- 2026-12-06（续二）：**SB8 归档收口，规格冻结**。交付：[SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md](../analysis/SIRCHMUNK_VS_HYBRID_BENCHMARK_REPORT.md)（逐桶 L1 矩阵、组级汇总、6 预注册检验、judge 一致率、拒答归因、Suite D 性能、成本、缺陷归因、选档建议与局限，仅聚合指标与脱敏案例）；`USAGE_GUIDE` 选档建议按实测更新；用户裁决 = MR 台账 #1 更新不关闭（引用本报告作模式先验）、指标暂不回流 `evaluate.py`（回流留待另起提案）；SB6/SB7 门控未触发，经用户裁决随冻结移入 [sirchmunk-hybrid-benchmark-followups_backlog.md](../backlog/sirchmunk-hybrid-benchmark-followups_backlog.md)。§6 验收清单 7/7 全勾。规格自本条起冻结为 [SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md](SIRCHMUNK_HYBRID_BENCHMARK_SPEC_frozen.md)。

---

## 6. 验收清单

- [x] 同一冻结快照上，Hybrid 两组与 Sirchmunk 两组检索的文件集合完全一致，生产 `data/db/` 未被写入（SB2/SB4/SB5 三次运行前后聚合哈希一致，`sb4-suite-a/config_snapshot.json`）
- [x] Suite A 报告给出 6 桶 × 全部必跑组的 L1 / L2 指标与 95% CI，以及 6 个预注册比较的 Holm 校正 p 值（`summary.json`；归档报告 §3–§4）
- [x] 报告写明两侧实际生成模型与端点、sidecar 上游 commit、配置快照哈希（归档报告 §2：`deepseek-v4.1-flash` @ OpenCode / DeepSeek 直连、`b314e11`、`ce1205782d88189f`）
- [x] DEEP 的 PDF 题、DocQA 0-token 题、超时题分别单列，未混入主指标（A1/A2 双口径 + `zero_llm_path` 标记；Suite D 超时梯度单列）
- [x] Judge 人工抽检一致率达到 D4 门槛，`indeterminate` 条数单列（0.9481 ≥ 0.85；indeterminate = 0）
- [x] 离线单测全绿、`check_redlines.py` 0 违规、全量禁网 pytest 全绿（3660 passed / 38 skipped / 1 xfailed）
- [x] 回写完成（§7，2026-12-06 SB8）

## 7. 实现合入后的回写清单

- `docs/analysis/`：新增对比分析报告并登记 `docs/MOC.md` 与根目录 README 导航表
- `docs/reference/USAGE_GUIDE.md`：Agentic 与 Hybrid 选档建议按实测更新
- [mode-router-followups_backlog.md](../backlog/mode-router-followups_backlog.md) #1：按 SB8 裁决关闭或更新
- [agentic-third-route-chat-webui_backlog.md](../backlog/agentic-third-route-chat-webui_backlog.md)：提供第三路收益评估所需的基线引用
- [03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md) 为冻结文档，不回填；S3 A/B 实测结果以本规格与分析报告为准

## 8. 隐私与许可证注记

- **外发边界**：门控运行会把语料片段与题目发往两个外部端点：主项目 `llm` / embedding（OpenCode），以及 sidecar 配置的 LLM（本机为 DeepSeek 直连）。与生产 Chat / Agentic 的外发边界相同，但语料范围由 D6 决定。
- **落盘**：原始文档、逐题 prompt 与回答、个人路径只落 gitignored `cache/benchmarks/sb/`；归档报告只含聚合指标与脱敏案例（RMU0 先例）。配置快照不含密钥。
- **外部数据集**：HotpotQA 为 CC BY-SA 4.0；enwiki 语料体量大，均不进 git，只记录文件清单与抽样校验和。
- **默认关闭**：未设置 `RAG_BENCHMARK_LIVE=1` 时脚本零网络调用。
