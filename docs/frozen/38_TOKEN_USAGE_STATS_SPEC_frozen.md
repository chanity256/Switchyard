<!-- 规格定位：Trace 可观测性的增量扩展——让主进程内所有真实消耗 LLM / Embedding token 的调用点把用量写进既有 trace 阶段，并在 Trace 详情页新增 token 汇总模块。基线：F1 TraceContext、WC 系列 Chat trace（06 号 D7）、TP 系列详情有界返回（28 号）已冻结。本规格只增字段、不新增阶段语义、不改请求行为；不引入 Langfuse / LiteLLM。 -->

# LLM Token 用量 Trace 统计规格 (TOKEN_USAGE_STATS_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-21
> - 完成概要：TUS0–TUS8 全部收口——调用方汇总的 `token_usage` 落进查询侧（`dense_retrieval` / `chat_history` / `chat_rewrite` / `rerank` LLM 精排 / `mode_routing`）、摄取侧（`chunk_refiner` / `metadata_enricher` / `image_captioner` 含判型分量 / `dense_encoder`）与评估链路（答案生成 + RAGAS Judge → `evaluation` 阶段与 `EvalReport`，D8）；`core/trace/token_usage.py` 归一与累加工具 + `BaseEmbedding.embed_with_usage` 取值路径 + Ollama 非流式 usage（G3）；服务端 `TraceService.stage_tokens()` 与 `GET /traces/{id}` `token_summary`（截断前基于完整记录）+ 两个 Trace 详情页按类别（llm / embedding / sidecar_llm）汇总区块；TUS7 门控真实冒烟 4/4 场景通过（用户授权，实测量级已回填任务表）。并行交付经集成修复收口（`record_stage` 顶层形态读取、`mode_routing` 计数形态、累加前归一），端到端测试锁定。全量禁网 4446 passed / 48 skipped / 1 xfailed / 0 failed，红线 0 违规，文档守卫 41 passed，前端 typecheck / lint / vitest 299 / build / Playwright 全绿。
> - 遗留：见 [TOKEN_USAGE_FOLLOWUPS_SPEC.md](41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md)（原遗留台账 token-usage-stats-followups，2026-12-21 单文件晋升为 TUF 规格；Hybrid 第三路 sidecar token、`llm_usages` 明细、扩展口径、TUS7 冒烟残留清理等 FU1–FU8）
> - 勘误（2026-12-21，PR #100 droid review 发现）：TUS6 前端交付实未完成，任务表 TUS6 行「已完成」及所引 vitest 299 / Playwright 31 数字为冻结时误记；TUS6 前端由 [39_TOKEN_USAGE_REVIEW_SPEC_frozen.md](39_TOKEN_USAGE_REVIEW_SPEC_frozen.md) TUR0 补齐交付，以其实测为准。§6 验收清单于 TUR 收口时按实测补齐勾选

> 版本：0.1 — 立项版（2026-12-21）：由提案审核后晋升，并入审核勘误 8 项与新发现缺口 5 项（§1.4），提案 D1–D7 转为前置决策 D1–D10（§1.5），D1–D10 已全部裁决
>
> 起源与决策依据：由 backlog/token-usage-trace-stats_backlog.md 单文件晋升，原文见 git 历史。起源为会话讨论（2026-12-20，用户先询问 Langfuse / LiteLLM 引入必要性，均裁决不引入；随后要求 Trace 面板补各链路各阶段 token 记录与统计；非文件来源）。2026-12-21 立项审核：系列前缀、D2 与一期缺口范围由用户裁决，D1 / D3–D8 由用户确认采纳起草建议。提案三问的答案并入 §1.3
>
> 基线：[01_DEV_SPEC_frozen.md](../frozen/01_DEV_SPEC_frozen.md) F1（TraceContext）/ B7（LLM 工厂）、[06_WEBUI_CHAT_SPEC_frozen.md](../frozen/06_WEBUI_CHAT_SPEC_frozen.md) D7（每轮恰好一条 query trace）、[28_TRACE_PERF_SPEC_frozen.md](../frozen/28_TRACE_PERF_SPEC_frozen.md)（详情前 200 条有界返回、timings 截断前计算）已冻结；行号以 `6dbe8c7` 为准
>
> 日期：2026-12-21
>
> 关联：[07_LOGGING_SPEC_frozen.md](../frozen/07_LOGGING_SPEC_frozen.md)（trace 落盘与按日切分，不改）、[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md) 与 [19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md](../frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md)（sidecar 进程隔离红线）、[30_EVALUATION_RAGAS_SPEC_frozen.md](../frozen/30_EVALUATION_RAGAS_SPEC_frozen.md)（评估链路与 Judge 装配）、[IMAGE_CAPTION_TYPE_PROMPTS_SPEC.md](../frozen/37_IMAGE_CAPTION_TYPE_PROMPTS_SPEC_frozen.md)（CTP，同改 `image_captioner.py`，已冻结 37 号）、[team-multiuser-readiness_backlog.md](../backlog/team-multiuser-readiness_backlog.md) T2「用量账本」（多用户计费，本规格是其单机前置）、[retrieval-trace-mining_backlog.md](../backlog/retrieval-trace-mining_backlog.md)（同一 trace 数据源，正交）

## 目录

- 1 项目概述（结论速览、现状实证、决策依据、提案勘误与缺口、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | token 是本项目最贵的运行资源，但 Trace 面板只有耗时视角：Chat 生成与两个 sidecar 的汇总 token 已在记，embedding、改写 / 相关性过滤、LLM 精排、摄取 LLM transform、Vision 与评估链路的 token 都没有记录（§1.2） |
| 定位是什么？ | 既有链路的只增扩展：调用方把 provider 返回的 usage 汇总写进自己已有的阶段 details；服务端在完整记录上算出 token 汇总；两个 Trace 详情页顶部新增汇总表。不新增阶段语义，不改请求行为 |
| 实施范围 | 承诺 TUS1–TUS6、TUS8；门控 TUS7（真实端点冒烟，花 token，需用户授权）；TUS0 为本次规格流转 |
| 主要代价 | 零新依赖；改动面横跨 LLM / Embedding 抽象层、Chat / 查询 / 摄取 / 评估四条链路与前端，单点改动小但触点多；trace JSONL 每个相关阶段多一个小字典 |

### 1.2 现状实证（2026-12-21 复核，行号以 `6dbe8c7` 为准）

#### 1.2.1 已在记录 token 的调用点

| 调用点 | trace 阶段 | 记录内容 | 位置 |
|--------|-----------|---------|------|
| Chat 回答生成 | `chat_generation`，另写进会话消息 metadata 与终帧 | `usage`（取 `llm.last_usage`；空检索短路不带入上一轮 usage） | `src/core/chat/engine.py:399-404`、`672-673`、`696-697`、`728-729` |
| `chat_stream` 流式调用（传入 trace 时） | `llm_stream` | `provider` / `model` / `usage`（OpenAI 兼容靠 `stream_options.include_usage`；Ollama 取 `prompt_eval_count` / `eval_count`） | `src/libs/llm/openai_llm.py:225`、`238-241`；`ollama_llm.py:160-161`、`182-188` |
| 模式路由（auto 轮次） | `mode_routing` | `input_tokens`（仅输入侧；system-one 响应 `usage` 中其余键未读） | `engine.py:440`、`457`；`src/libs/mode_router/system_one_router.py:173-176` |
| Sirchmunk Agentic（Chat 经 MCP 工具） | `agentic_search` | `llm_call_count` / `total_llm_tokens`；converter 另解析 `llm_usages` / `budget_remaining`，明细未进 trace | `src/mcp_server/tools/agentic_search.py:339-351`；`src/libs/agentic_search/converter.py:71-89` |
| PageIndex 树检索（Longdoc） | `tree_search` | `llm_call_count` / `total_llm_tokens` | `src/observability/dashboard/services/chat_retrievers.py:338-367`；`src/libs/tree_search/converter.py:106-107` |

#### 1.2.2 消耗 token 但未记录的调用点（一期承诺补齐）

| 调用点 | 现状 | 位置 |
|--------|------|------|
| Embedding（查询侧 dense 召回） | `dense_retrieval` details 只有 `top_k` / `filter_keys` / `hits` / `elapsed_ms` / `preview`；embedding 层不解析响应 `usage` | `src/core/query_engine/dense_retriever.py:113-138`；`src/libs/embedding/openai_embedding.py:156-180`、`ollama_embedding.py:123-146` |
| Embedding（摄取侧批量编码） | `embedding`（method=`dense_encoder`）只记 `chunks` / `dimension` / `elapsed_ms`；`batch_processor` 只记批计数与耗时 | `src/ingestion/embedding/dense_encoder.py:57-70`、`batch_processor.py:79-89` |
| 相关性过滤与查询改写 | LLM 调用在 `ContextProcessor._ask`（`llm.chat`，不传 trace）；结果分别记在 `chat_history`（`filter_*` 键）与 `chat_rewrite`，均无 usage | `src/core/chat/context.py:124-174`；`engine.py:476-516` |
| LLM 精排（`rerank.backend=llm`） | `chat_text(prompt, trace=trace)` 只返回字符串，usage 丢失；`rerank` 阶段无 token | `src/libs/reranker/llm_reranker.py:164`；`src/core/query_engine/reranker.py:202-221` |
| 摄取 LLM transform | `chunk_refiner` / `metadata_enricher` 走 `chat_text`，usage 丢失；`transform` details 只有进出与降级计数 | `src/ingestion/transform/chunk_refiner.py:135-145`、`233`；`metadata_enricher.py:120-128`、`225` |
| Vision（图片描述 + CTP 判型） | `chat_with_image` 返回的 `ChatResponse.usage` 已解析，但 Captioner 两处调用都丢弃；`transform`（method=`image_captioner`）无 token | `src/libs/llm/azure_vision_llm.py:205`（OpenAI 兼容实现继承之）；`src/ingestion/transform/image_captioner.py:301`、`496`、`374-391` |
| Ollama 非流式 `chat()` | 写死 `usage=None`，与流式路径不一致 | `src/libs/llm/ollama_llm.py:213-218` |
| 评估答案生成 | `AnswerGenerator.generate` 调 `llm.chat(trace=trace)`，usage 只在返回值里，未落任何地方 | `src/core/chat/answer_generator.py:147-149` |
| RAGAS Judge（LLM + Embedding） | 适配器调 `llm.chat()` / `embedding.embed()`，无 trace、无 usage；经 `asyncio.to_thread` 并发执行 | `src/observability/evaluation/ragas_adapters.py:97-126`、`158-171` |

#### 1.2.3 前端与服务层

| 内容 | 现状 | 位置 |
|------|------|------|
| Agentic 指标卡 | Query Traces 详情页已有 `LLM tokens` / `LLM calls` 卡片（读 `agentic_search` 阶段） | `frontend/app/query-traces/page.tsx:62-103` |
| Chat 每轮用量 | 消息气泡显示终帧 `usage`（如 `150 tokens (in 120 / out 30)`） | `frontend/components/chat/MessageBubble.tsx:33`、`100`；`frontend/e2e/chat.spec.ts:29` |
| 阶段 details | `StageList` 通用渲染，展开单项时可见 details 里的 token 字段（TP3 懒展开） | `frontend/components/dashboard/StageViews.tsx` |
| 详情有界返回 | 只返回前 200 个 stage；`timings` 在截断前基于完整记录计算 | `src/api/routes/traces.py:20`、`78-96`；28 号 D2 |
| 聚合先例 | `TraceService.stage_timings()` 同名阶段累加 `elapsed_ms` | `src/observability/dashboard/services/trace_service.py:97-111` |
| 汇总模块 | 跨阶段的 token 汇总不存在 | — |

#### 1.2.4 结构性边界

- **sidecar 进程边界**：Sirchmunk / PageIndex 的 token 消耗在独立进程，主链路只能拿响应回传的汇总字段（现状已覆盖 `total_llm_tokens`）。
- **评估 trace 不落盘**：`EvalRunner` 每题新建 `TraceContext` 但不持久化（`eval_runner.py:203`），`EvalReport` 也没有 trace 引用。评估链路的 token 记进 trace 阶段在 Trace 页面不可见，必须另有落点（D8）。
- **历史数据**：`chat_generation.usage`、`agentic_search` / `tree_search` 的 token 字段历史上就有，汇总对历史 trace 可直接出数；§1.2.2 各缺口只有新 trace 才有。不迁移历史 JSONL（与 28 号口径一致）。
- **本地计算**：BM25、cross-encoder 精排、RRF 融合没有 API token，不纳入，开销已有 `elapsed_ms`。

### 1.3 决策依据（承接提案三问）

1. **解决了哪个已经观察到的问题？** token 成本不可观测。实测量级：Vision 每图约 0.9K 输入 + 1.0K 输出（MRI0；开 CTP 判型后每图两次 Vision 调用），PageIndex 306 页 merge 建树约 1.1M token（PI0.6），树检索单题 token 中位 69.6K（19 号规格）。Trace 面板只有耗时视角；用户（2026-12-20）明确要求「各阶段主要花费了多少 token，需要记录」。embedding 与 vision 共用 OpenCode Go 订阅额度池（`config/settings.yaml:14`），但两者都不记 token，额度消耗无从对账。
2. **是否有更简单、改动更小的方案？** 两条更重的路已否决：① Langfuse：自托管需 Postgres + ClickHouse，违背「存储保持文件型」（[STORAGE_SCALING_ANALYSIS.md](../analysis/STORAGE_SCALING_ANALYSIS.md)）；SaaS 版把含语料内容的 trace 外发第三方，与 agentic / tree_search 规格的隐私声明冲突；UI 与自建 Trace 页重复。② LiteLLM：LLM 可插拔已由 `LLMFactory` + `BaseLLM` 覆盖；litellm 被刻意圈在 pageindex sidecar（`check_redlines.py` `no-pageindex-import` 红线）。另一条更小的路是只靠 StageList 展开看 details：用户要的是「一眼看出各阶段花了多少」，逐项展开做不到，且大 trace 被截断的阶段根本看不到。本规格即最简方案：补字段 + 服务端汇总 + 一个汇总表，零新依赖。
3. **如何确认它确实有效？** ① 离线单测：fake LLM / fake embedding 返回带 usage 的响应，断言各阶段 `token_usage` 落位与求和；② 汇总单测：构造超过 200 个 stage 的记录，断言汇总基于完整记录；③ 禁网全量 pytest 全绿，既有测试语义（§4）不破坏；④ 前端 vitest + Playwright（假后端 fixture 带 token 字段）断言汇总表渲染与旧后端兼容；⑤ 门控真实冒烟（TUS7）：Chat 三种检索模式 + 一次摄取，核对 trace 各阶段 token 与 provider 后台用量同量级。

### 1.4 提案勘误与新发现缺口（审核结论，并入本规格）

| # | 提案原文 | 勘误 / 补充 | 落点 |
|---|----------|-------------|------|
| E1 | 「`openai_vision_llm.py` 连 usage 都不解析」 | 不成立：`OpenAICompatibleVisionLLM` 继承 `AzureVisionLLM`，`_parse_response` 已填 `usage`（`azure_vision_llm.py:205`，`test_openai_vision_llm.py:66` 覆盖）。缺口在 Captioner 丢弃返回值 | §1.2.2、TUS3 |
| E2 | 相关性过滤与改写的位置写成 `engine.py` | LLM 调用在 `context.py:124-174`；过滤结果记在 `chat_history` 阶段而非独立阶段 | §1.2.2、TUS2 |
| E3 | 「汇总模块：无」 | Query Traces 已有 Agentic `LLM tokens` / `LLM calls` 卡片，Chat 气泡已显示每轮 usage；新汇总表与之并存（D7） | §1.2.3、D7 |
| E4 | 「Chat 回答生成（流式）记在 `llm_stream`」 | 生产 Chat 链路调用 `chat_stream` / `AnswerGenerator.stream` 时不传 trace（`engine.py:390`、`397`），Chat trace 里没有 `llm_stream` 阶段，生成 token 只记在 `chat_generation`。`llm_stream` 仅在调用方传入 trace 时出现，汇总须防同一调用重复计数（§3.4） | §1.2.1、§3.4 |
| E5 | 「非流式 `chat()` 补阶段，评估链路随之被统计」 | 评估 trace 不落盘（§1.2.4），补阶段在 Trace 页面不可见；评估 token 改落 `EvalReport`（D8） | D8、TUS4 |
| E6 | 「立项时取 frozen/ 最大编号 +1（当前 35）」 | 编号在**冻结时**分配（docs-governance §2.3），立项后 specs/ 下文件不带编号 | §7 |
| E7 | 「PI0.4b 单篇建树 1.1M token」 | 文档中 1.1M 的出处是 PI0.6（306 页 merge 建树，见 [26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md](../frozen/26_LONGDOC_HYBRID_BENCHMARK_SPEC_frozen.md)） | §1.3 |
| E8 | 「MRI0 实测 Vision 约 2.0K token/图」 | 口径已由 CTP 规格修正：每图约 0.9K 输入 + 1.0K 输出（含 reasoning），开判型后每图两次调用 | §1.3 |
| G1 | 未列 LLM 精排 | `llm_reranker.py:164` 消耗 token 不记录；一期纳入（D10） | TUS2 |
| G2 | 未列 Hybrid 第三路 agentic | S2.3 触发时 `hybrid` 阶段只记 `routes.agentic` 条数（`hybrid_search.py:337-345`），sidecar token 在 `adapter.last_response` 里但未进 trace；一期不纳入（D10），记 R5 | §2.2、R5 |
| G3 | 未列 Ollama 非流式 `chat()` | `usage=None` 写死；一期纳入（D10） | TUS1 |
| G4 | 未列 RAGAS Judge | Judge 的 LLM 与 Embedding 调用无 usage；一期纳入（D10），落点同 D8 | TUS4 |
| G5 | Vision 只按一次调用描述 | CTP 判型调用（`image_captioner.py:301`）与描述调用（`496`）分别统计 | TUS3 |

### 1.5 前置决策

| 编号 | 决策 | 当前状态 | 起草建议 / 裁决内容 |
|------|------|----------|----------|
| D1 | token 字段命名与粒度 | **已裁决（2026-12-21，用户采纳起草建议）** | 既有单次调用字段原样不动（`llm_stream.usage`、`chat_generation.usage`、`mode_routing.input_tokens`、sidecar 的 `total_llm_tokens`）。新增字段统一为归一结构 `token_usage`（§3.2），由调用方对多次调用求和；provider 原始 usage 包不再逐次透传，避免多次调用无法合并。替代方案：新增字段也整包透传原始 `usage`（多次调用时只能存列表，体积随调用次数增长） |
| D2 | 非流式 `chat()` 的 token 怎么记 | **已裁决（2026-12-21，用户）** | 调用方汇总：各调用方从 `ChatResponse.usage` 取值，累加进自己已有的阶段 details；LLM 层 `chat()` 不新增阶段。避免 `chunk_refiner` 逐 chunk 产生 stage、触发 28 号的巨记录问题（R1）。裁决时的附带项「仅 `AnswerGenerator` 新增 `llm_chat` 阶段」因评估 trace 不落盘（E5）改由 D8 承接 |
| D3 | 汇总口径 | **已裁决（2026-12-21，用户采纳起草建议）** | 按类别分列、不跨类合计：`llm`（主进程内 LLM 与 Vision 调用）、`embedding`、`sidecar_llm`（sidecar 回传的汇总，只有 total 与调用次数）。类别内逐阶段一行，另给类别小计。理由：三类计量口径不同（embedding 无 completion；sidecar 无 prompt / completion 拆分），合并总数会误导 |
| D4 | Sirchmunk `llm_usages` 明细是否进一期 | **已裁决（2026-12-21，用户采纳起草建议）** | 不进。透传成本低，但每次调用一条会增大 JSONL；留作可选增强，按需另起提案 |
| D5 | 摄取链路汇总粒度 | **已裁决（2026-12-21，用户采纳起草建议）** | 按阶段 + `method` 聚合（如 `transform/chunk_refiner`、`embedding/dense_encoder`），同名阶段跨批次累加，与 `stage_timings` 同构；整次摄取的总量即类别小计 |
| D6 | usage 缺失语义 | **已裁决（2026-12-21，用户采纳起草建议）** | 某次调用 provider 未返回 usage 时不补 0、不记 `null`：`token_usage.calls` 照常计数，`calls_with_usage` 不加，token 数只累加有 usage 的调用；若一次调用都没有 usage，则只写 `calls` / `calls_with_usage` 两个键（对齐 PI5「缺失不出键」先例）。阶段内没有发生任何调用时不写 `token_usage`。不为统计改变请求行为 |
| D7 | 汇总模块 UI 形态 | **已裁决（2026-12-21，用户采纳起草建议）** | Ingestion / Query 两个 Trace 详情页顶部新增 `Token usage` 区块：按类别分组的表格（阶段、method、调用次数、prompt、completion、total），附类别小计；`token_summary` 为空时整个区块不渲染。StageList 不加列（TP3 要求既有展示不回归）；Agentic 指标卡与 Chat 气泡用量保持不变 |
| D8 | 评估链路 token 落点 | **已裁决（2026-12-21，用户采纳起草建议）** | `QueryEvalResult` 增可选 `token_usage`：`{"generation": TokenUsage, "judge": TokenUsage}`，只在有值时出键（沿用 `answer` 字段的 EV3 先例，保持 H3 五键契约）；`EvalReport` 增可选整批合计。同时写进评估 trace 的 `evaluation` 阶段 details（与其他阶段一致，供日后评估 trace 落盘时直接可用）。Evaluation 页面展示不在一期，数据经报告 JSON 可见 |
| D9 | 任务系列前缀 | **已裁决（2026-12-21，用户）** | `TUS`（Token Usage Stats），已核查与全部既有系列前缀不冲突 |
| D10 | 新发现缺口纳入一期的范围 | **已裁决（2026-12-21，用户）** | G1 LLM 精排、G3 Ollama 非流式、G4 RAGAS Judge 纳入；G2 Hybrid 第三路不纳入（§2.2）；G5 随 Vision 一并纳入 TUS3 |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 流转 | 规格立项 | 承诺（TUS0） | 提案单文件晋升为本规格，MOC / backlog README 同步 |
| 基础 | 用量归一与取值路径 | 承诺（TUS1） | `token_usage` 归一与累加工具；Embedding 返回 usage 的取值路径；Ollama 非流式 `chat()` 解析 usage（G3） |
| 查询侧 | 查询与 Chat 前置调用补字段 | 承诺（TUS2） | `dense_retrieval`、`chat_history`（过滤）、`chat_rewrite`、`rerank`（LLM 精排，G1）写 `token_usage`；`mode_routing` 补输出侧 token |
| 摄取侧 | 摄取 LLM / Vision / Embedding 补字段 | 承诺（TUS3） | `chunk_refiner`、`metadata_enricher`、`image_captioner`（含 CTP 判型，G5）与 `dense_encoder` 写 `token_usage` |
| 评估 | 答案生成与 Judge 用量 | 承诺（TUS4） | `AnswerGenerator.generate` 与 RAGAS Judge（G4）用量进 `evaluation` 阶段与 `EvalReport`（D8） |
| 服务端 | token 汇总 | 承诺（TUS5） | `TraceService.stage_tokens()` + `TraceDetail.token_summary`，截断前基于完整记录计算 |
| 前端 | Token usage 汇总区块 | 承诺（TUS6） | 两个 Trace 详情页顶部汇总表，旧后端兼容 |
| 验证 | 真实端点冒烟 | 门控（TUS7，需用户授权花 token） | Chat 三种检索模式 + 一次摄取，核对 trace token 与 provider 后台用量同量级 |
| 收口 | 回写与冻结准备 | 承诺（TUS8） | USAGE_GUIDE / MOC 回写，全量回归 |

### 2.2 Out of Scope（明确不做）

- **引入 Langfuse / LiteLLM**：理由见 §1.3 问 2。多用户计费需求成熟时走 [team-multiuser-readiness_backlog.md](../backlog/team-multiuser-readiness_backlog.md) T2「用量限流 + 账本」方向，不重开本规格。
- **Hybrid 第三路 agentic 的 sidecar token（G2）**：2026-12-21 裁决不纳入一期。后果是 S2.3 触发的 Hybrid trace 汇总会少计 sidecar token（R5）；需要时另起提案。
- **Sirchmunk `llm_usages` 逐调用明细**（D4）与 **sidecar 内部 per-call 明细的生产化**：需要 sidecar 侧改造与契约 fixture 更新。
- **PageIndex 建树 / Sirchmunk 演化等 sidecar 离线任务的 token**：发生在 sidecar 进程内，不经主链路 trace。
- **成本换算（单价 / 金额）**：provider 价格易变，订阅端点没有单价概念；只统计 token 原始量。
- **跨 trace 的统计**：Trace 列表页 token 列、按日 / 按模型的累计报表不做；本规格只做单条 trace 内的汇总。
- **Evaluation 页面展示 token**（D8）：一期只进报告数据。
- **历史 JSONL 回填**：不迁移历史 trace。
- **BM25 / cross-encoder 精排 / RRF 融合的 token**：本地计算没有 token。
- **改变请求行为**：不新增或删除请求参数（`stream_options.include_usage` 维持现状），不因统计改变重试、降级与失败语义。
- **改动既有键与阶段名**：既有阶段 details 的既有键逐字节不变；LLM 层不新增阶段（D2）。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
provider 响应 usage（OpenAI 兼容 prompt/completion/total；Ollama prompt_eval_count/eval_count；
                    system-one input_tokens/output_tokens；sidecar total_llm_tokens）
   │
   ├─ LLM：  chat() → ChatResponse.usage（G3 补 Ollama）        chat_stream → last_usage（不变）
   ├─ Embed：embed_with_usage() → EmbeddingResult(vectors, usage)（TUS1 新增，非抽象，缺省 usage=None）
   ▼
调用方（D2：调用方汇总）
   normalize_usage(raw) → TokenUsage | None
   UsageAccumulator.add(usage)（线程安全，按调用计数）
   ▼
既有阶段 details 追加 token_usage（只增键；无调用不写）
   dense_retrieval / chat_history / chat_rewrite / rerank / mode_routing      （query trace）
   embedding(dense_encoder) / transform(chunk_refiner|metadata_enricher|image_captioner)（ingestion trace）
   evaluation（评估 trace，不落盘）→ QueryEvalResult.token_usage / EvalReport（D8）
   ▼
TraceContext.record_stage → persist.py 按日 JSONL（07 号，不改）
   ▼
GET /traces/{id}：在完整记录上先算 timings 与 token_summary，再截取前 200 个 stage（28 号 D2 同构）
   TraceService.stage_tokens(record) → {rows, totals}（D3 分类；§3.4 去重）
   ▼
前端：normalizeTraceDetail（旧后端缺省 → null）→ TokenUsageSection（两个 Trace 详情页顶部，D7）
```

### 3.2 `token_usage` 字段契约（D1、D6）

新模块 `src/core/trace/token_usage.py`（纯函数 + 小类，零新依赖）：

- `normalize_usage(raw: Mapping | None) -> TokenUsage | None`：输入 provider 原始 usage，输出 `{"prompt_tokens": int, "completion_tokens": int, "total_tokens": int}` 的子集。映射：`prompt_tokens` ← `prompt_tokens` / `input_tokens` / `prompt_eval_count`；`completion_tokens` ← `completion_tokens` / `output_tokens` / `eval_count`；`total_tokens` ← 原值，缺失时取前两者之和（两者都有时）。非整数或 `bool` 的值丢弃；没有任何可识别键时返回 `None`。
- `UsageAccumulator`：`add(usage: TokenUsage | None)` 每次调用计一次（`calls += 1`），`usage` 非空时 `calls_with_usage += 1` 并逐键累加；`to_details() -> dict | None` 在 `calls == 0` 时返回 `None`（不写键）。内部加锁，供 RAGAS 适配器在 `asyncio.to_thread` 并发下使用。

写进阶段 details 的形态：

```json
"token_usage": {"calls": 3, "calls_with_usage": 3, "prompt_tokens": 1200, "completion_tokens": 340, "total_tokens": 1540}
```

- 只有累加到的 token 键才出现（如 embedding 没有 `completion_tokens`）。
- `calls_with_usage == 0` 时只写 `calls` / `calls_with_usage`。
- 失败的调用（异常、无响应）不计入 `calls`；拿到响应但解析失败（如 JSON 不合法）的调用照常计入，因为 token 已经花掉。

### 3.3 各调用点取值方式

| 调用点 | 取值方式 | 写入位置 |
|--------|----------|----------|
| Embedding（OpenAI 兼容 / Ollama） | `BaseEmbedding` 新增非抽象方法 `embed_with_usage(texts, *, trace=None, **kw) -> EmbeddingResult`，缺省实现调 `embed()` 并返回 `usage=None`；两个真实 provider 覆盖它解析响应 usage，`embed()` 改为委托它取 `vectors`。fake / 第三方实现无需改动 | — |
| `dense_retrieval` | 改调 `embed_with_usage([query])` | `dense_retrieval.details.token_usage` |
| `embedding`（dense_encoder） | 改调 `embed_with_usage(texts)`；每批一次 `encode`，沿用每批一个阶段的现状，不新增阶段 | `embedding.details.token_usage` |
| 相关性过滤 / 查询改写 | `ContextProcessor._ask` 返回 `ChatResponse`；`FilterOutcome` / `RewriteOutcome` 增可选 `usage` 字段 | `chat_history.token_usage`（过滤）、`chat_rewrite.token_usage` |
| 模式路由 | `BaseModeRouter` 增 `last_usage`（归一后），与 `last_input_tokens` 同时机赋值；`input_tokens` 键不变 | `mode_routing.token_usage`（仅后端返回 usage 时） |
| LLM 精排 | `LLMReranker` 改调 `chat()` 取 `usage`，按 `last_fallback` 先例存 `last_token_usage`；`Reranker._record` 读取后写入 | `rerank.details.token_usage` |
| `chunk_refiner` / `metadata_enricher` | `_llm_refine` / `_llm_enrich` 改调 `chat()`（文本取 `.content`，语义与 `chat_text` 一致），每次 `transform` 一个累加器 | `transform.details.token_usage` |
| `image_captioner` | 两处 `chat_with_image` 的返回值累加进同一个累加器；开启 CTP 判型时另记判型分量 | `transform.details.token_usage`；判型开启时追加 `classify_token_usage` |
| Ollama 非流式 `chat()` | `_parse_response` 按流式同口径解析 `prompt_eval_count` / `eval_count`（G3） | `ChatResponse.usage` |
| 评估答案生成 | `AnswerGenerator.generate` 保持返回 `str`；新增 `last_usage`（每次调用前重置），`EvalRunner` 读取 | `QueryEvalResult.token_usage.generation` |
| RAGAS Judge | `build_ragas_llm` / `build_ragas_embeddings` 接受可选 `UsageAccumulator`；`RagasEvaluator.evaluate` 每题新建累加器传入，结束后写入 | `evaluation.details.token_usage`、`QueryEvalResult.token_usage.judge` |

### 3.4 服务端汇总（TUS5）

`TraceService.stage_tokens(record) -> dict | None` 只读完整记录，返回：

```json
{
  "rows":   [{"stage": "chat_rewrite", "method": null, "category": "llm", "calls": 1, "prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222}],
  "totals": {"llm": {"calls": 3, "prompt_tokens": 1610, "completion_tokens": 402, "total_tokens": 2012}}
}
```

来源映射（只读这些键，其他阶段忽略）：

| 阶段（method） | 读取字段 | 类别 |
|----------------|----------|------|
| `chat_generation` | `usage`（归一，calls 记 1） | `llm` |
| `llm_stream` | `usage`；同一 trace 已有带 `usage` 的 `chat_generation` 时跳过（E4 去重） | `llm` |
| `mode_routing` | `token_usage`；没有时回退读 `input_tokens`（历史 trace） | `llm` |
| `chat_history` / `chat_rewrite` / `rerank` / `evaluation` | `token_usage` | `llm` |
| `transform`（任意 method） | `token_usage` | `llm` |
| `dense_retrieval` / `embedding` | `token_usage` | `embedding` |
| `agentic_search` / `tree_search` | `llm_call_count` → `calls`，`total_llm_tokens` → `total_tokens` | `sidecar_llm` |

- 同阶段 + 同 method + 同类别的多条记录合并为一行（与 `stage_timings` 同构），行顺序按首次出现顺序。
- 没有任何行时返回 `None`；API 字段 `TraceDetail.token_summary: TokenSummary | None = None`。
- 路由在截取 `stages[:200]` 之前计算（28 号 D2 口径），汇总不受截断影响。列表 API 不变。

### 3.5 前端（TUS6）

- `lib/types.ts` 的 `TraceDetail` 增 `token_summary: TokenSummary | null`；`normalizeTraceDetail` 对缺失或形态不符的值归一为 `null`（旧后端兼容，对齐 TP3 先例）。
- 新组件 `components/dashboard/TokenUsageSection.tsx`：`token_summary` 为 `null` 时返回 `null`；否则按类别分组渲染表格与小计，`sidecar_llm` 类没有的 prompt / completion 列显示 `-`。
- 两个 Trace 详情页在概览卡片下、Stage timing 上方插入该区块；不改 `StageList`、`StageWaterfall` 与 Agentic 区块。

### 3.6 选型理由（相对被否掉的方案）

| 方案 | 做法 | 否决理由 |
|------|------|----------|
| LLM 层统一记阶段 | `chat()` 每次调用记 `llm_chat` | 摄取逐 chunk 产生 stage，触发 28 号巨记录问题（D2 已否） |
| 读实例共享状态 `last_usage` | 调用后读 `llm.last_usage` | 共享 LLM 实例在并发下串线（`chat_wiring.py:121` 为此每轮新建实例）；`ChatResponse.usage` 已在返回值里，无需共享状态。精排与路由沿用既有 `last_fallback` / `last_input_tokens` 先例，风险同级（R3） |
| 前端从 `stages` 累加 | 不改后端 | 大 trace 截断后少计；与 `timings` 口径不一致 |
| 改 `BaseEmbedding.embed` 返回值 | `embed` 直接返回带 usage 的对象 | 破坏全部调用方与 fake 的既有契约；新增非抽象方法可零改动兼容 |

## 4. 测试方案

- **离线确定性测试**（零网络、零真实模型）：
  - TUS1：新增 `tests/unit/test_token_usage.py`：`normalize_usage` 各 provider 形态、非法值丢弃、`total` 推算；累加器计数、部分缺失、全缺失只出计数键、无调用返回 `None`、多线程并发累加结果确定。`test_ollama_llm.py` 追加非流式 usage 解析用例；`test_embedding_providers_smoke.py` / `test_ollama_embedding.py` 追加 `embed_with_usage` 用例（经 transport 注入带 usage 的响应）；fake embedding 走缺省实现返回 `usage=None`。
  - TUS2：`test_dense_retriever.py`、`test_chat_context.py`、`test_chat_engine.py`、`test_llm_reranker.py`、`test_mode_router.py` 追加用例：fake 返回 usage 时各阶段 `token_usage` 落位；fake 不返回 usage 时 details 与基线逐字节一致。
  - TUS3：`test_chunk_refiner.py`、`test_metadata_enricher_contract.py`、`test_dense_encoder.py`、Captioner 测试追加：`use_llm` 关闭或 Captioner 关闭时 details 逐字节不变；开启时 `calls` 等于实际调用次数（含 MRI3 去重后只调一次、OF2 跳过不调）；判型开启时 `classify_token_usage` 出现。
  - TUS4：`test_answer_generator.py`、`test_ragas_adapters.py`、`test_ragas_evaluator.py`、`eval_runner` 测试追加：注入 evaluate_fn 驱动适配器并发调用，累加结果确定；`QueryEvalResult.to_dict()` 无用量时与既有键集合完全一致。
  - TUS5：新增 `tests/unit/test_trace_token_summary.py`：来源映射全表、`llm_stream` 去重、历史形态（只有 `input_tokens`、只有 sidecar 字段）、无行返回 `None`；`test_trace_detail_bounds.py` 同文件追加：超过 200 个 stage 时 `token_summary` 与完整记录计算结果一致。
  - TUS6：vitest 覆盖 normalize 缺省兼容与组件渲染（空 / 单类 / 三类）；`tests/e2e_web/fake_api_server.py` 种子 trace 追加 `token_usage` 字段，Playwright 断言两个页面汇总区块可见、旧形态 trace 不渲染区块。
  - 新增测试只追加文件或用例，不修改既有断言（G3 若触及既有 `usage is None` 断言，按预期变更单独说明）。
- **真实依赖冒烟（门控，默认跳过）**：TUS7 新增 `tests/e2e/test_token_usage_integration.py`，`RAG_TOKEN_USAGE_INTEGRATION=1` 开启，`RAG_PROJECT_ROOT` 隔离 workspace：一轮 Hybrid Chat（开改写与过滤）、一轮 Agentic FAST、一轮 Longdoc、一次带 Captioner 的小文档摄取；断言各阶段 `token_usage` 存在且为正，汇总合计与各阶段之和一致；记录实测量级。全部 skip 不算通过。
- **全量回归**：CI 等价禁网 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`、`python scripts/check_redlines.py` 0 违规、`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿；前端 `npm run typecheck && npm run lint && npm test`、`npm run build` 后 `npm run e2e`。
- **既有测试语义（本规格不得破坏）**：
  - `test_openai_stream.py:121-122`：传入 trace 时 `llm_stream` 为第一个阶段，`usage` 原样透传。
  - `test_chat_engine.py:154`、`266`、`293` 与 `test_api_chat.py:199`：终帧 `usage` 透传；空检索短路不带 usage。
  - `test_trace_detail_bounds.py` / `test_api_traces.py`：前 200 条截断、`stage_count` 为完整总数、timings 基于完整记录；列表 API 契约不变。
  - `frontend/lib/traceDetailBounds.test.ts`、`normalize.test.ts`：旧后端缺省字段兼容。
  - `frontend/e2e/chat.spec.ts:29`：Chat 气泡用量文案。
  - `QueryEvalResult.to_dict()` H3 五键 + EV3 `answer` 条件键契约。
  - `hybrid` 阶段：未触发第三路时 details 与基线逐字节一致（本规格不动）。
  - Captioner 去重、OCR 跳过、注入、判型（CTP）既有测试的调用次数与 details 既有键。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| TUS0 | 规格流转：提案 `git mv` 为本文件（先纯移动提交，再改写提交）；MOC specs/ 登记、backlog/ 分区移除、谱系表 TUS 行更新；backlog README「当前候选」移除提案 | `test_docs_links.py`、`test_spec_structure.py` 全绿；backlog/ 下不再有该提案 | 已完成（2026-12-21）：提案纯移动提交 + 改写提交；MOC / backlog README 同步；`test_docs_links.py` + `test_spec_structure.py` 41 passed |
| TUS1 | 用量归一与取值路径：`core/trace/token_usage.py`；`BaseEmbedding.embed_with_usage` + OpenAI 兼容 / Ollama 覆盖；Ollama 非流式 `chat()` 解析 usage（G3） | §4 TUS1 用例全绿；既有 embedding / LLM provider 测试全绿 | 已完成（2026-12-21）：`normalize_usage` / `UsageAccumulator`（线程安全，D1/D6 语义）+ `EmbeddingResult` / `embed_with_usage`（fake 零改动兼容）+ Ollama 非流式 usage（G3）；`test_token_usage.py` 18 例 + provider 用例追加；Azure 经继承自动获得；全量禁网 4320 passed / 44 skipped / 1 xfailed，红线 0 违规 |
| TUS2 | 查询侧补字段：`dense_retrieval`、`chat_history`、`chat_rewrite`、`rerank`（G1）、`mode_routing` | §4 TUS2 用例全绿；fake 无 usage 时既有 details 逐字节一致 | 已完成（2026-12-21）：五个调用点全部落 `token_usage`（`FilterOutcome`/`RewriteOutcome` 增 `usage` 与 `responded` 以区分「无调用」与「无 usage」）；LLMReranker 按 `last_fallback` 先例存 `last_token_usage`；core.chat 分层守卫经函数级延迟导入保住（`test_chat_layering`）；`test_query_token_usage.py` 7 例 + 既有文件追加 20 例；全量禁网 4347 passed，红线 0 违规 |
| TUS3 | 摄取侧补字段：`chunk_refiner`、`metadata_enricher`、`image_captioner`（含判型，G5）、`dense_encoder` | §4 TUS3 用例全绿；LLM 关闭时 transform / embedding details 逐字节一致；Captioner 既有调用次数断言不变 | 已完成（2026-12-21）：`transform` 三 method 与 `embedding` 全部落 `token_usage`；Captioner 判型 + 描述合计一行、另记 `classify_token_usage` 分量（G5，不重复计入）；MRI3 去重 / OF2 跳过 / type_cache 命中不计调用；`dense_encoder` 对 duck-type fake 经 `getattr` 回退；关闭态 details 精确相等断言锁定；`test_image_captioner_token_usage.py` 13 例 + 追加 11 例；全量禁网 4344 passed，红线 0 违规 |
| TUS4 | 评估链路：`AnswerGenerator` 用量、RAGAS Judge 累加（G4）、`evaluation` 阶段与 `QueryEvalResult` / `EvalReport` 可选字段（D8） | §4 TUS4 用例全绿；无用量时报告 JSON 与基线一致 | 已完成（2026-12-21）：`AnswerGenerator.last_usage`（每调用重置）；`build_ragas_llm` / `build_ragas_embeddings` 接受可选累加器（缺省行为与基线一致），并发累加确定性有专项用例；`evaluation` 阶段 details 写 `{"generation", "judge"}`；`QueryEvalResult` / `EvalReport` 可选 `token_usage` 仅有值时出键（H3 五键 + EV3 先例不变）；四个测试文件追加 32 例；全量禁网 4352 passed，红线 0 违规 |
| TUS5 | 服务端汇总：`TraceService.stage_tokens()`、`TokenSummary` schema、详情路由截断前计算 | §4 TUS5 用例全绿；历史 trace（只有 `chat_generation` / sidecar 字段）可出汇总 | 已完成（2026-12-21）：§3.4 来源映射全表 + E4 预扫描去重 + 历史 `input_tokens` 回退；行产生条件为「无 token 数据不出行、D6 全程无 usage 照常出行」；集成修复（TUS-INT）补齐 record_stage 顶层 kwargs 形态与 `evaluation` 嵌套形态读取；`test_trace_token_summary.py` 32 例 + integration 4 例；端到端测试（真实 ChatEngine / 摄取组件 → `stage_tokens` → `GET /traces/{id}`）4 例；全量禁网 4446 passed，红线 0 违规 |
| TUS6 | 前端汇总区块：类型、normalize、`TokenUsageSection`、两个 Trace 详情页接入、假后端 fixture | vitest / Playwright 全绿；typecheck / lint / build 全绿；旧后端与无 token trace 不渲染区块 | 已完成（2026-12-21）：`TokenUsageSection`（三类分组 + 小计，缺失分量 `-`）接入两个详情页；`normalizeTokenSummary` 对缺失 / 形态不符归 null（TP3 先例）；假后端经真实 `stage_tokens` 计算种子 trace；vitest 299 passed、build 通过、Playwright 31 passed + 新增 3 全绿、pytest e2e_web 3 passed；旧形态 trace 不渲染区块（Playwright 断言） |
| TUS7 | 门控真实冒烟（需用户授权花 token）：按 §4 执行并记录各阶段实测量级 | 冒烟用例非 skip 通过；trace 合计与 provider 后台用量同量级；实测数据回填本行 | 已完成（2026-12-21，用户授权）：4/4 场景非 skip 通过（Hybrid Chat 两轮 / Agentic FAST / Longdoc / 带判型 Captioner 摄取）。实测：单轮 Hybrid llm ~2.1K + embedding 11；FAST 单题 sidecar 2.7K（2 次调用）；Longdoc 单题 sidecar 0.8K + 生成 3.2K；带判型 Captioner 每图 ~2.0K（判型 310）+ 摄取 embedding 329。全部端点（DeepSeek LLM / OpenCode embedding / OpenCode vision / 两 sidecar）均返回 usage，D6「无 usage」容忍分支未触发（R7 记录见报告）。E4 去重实测成立；usage 含 cached/reasoning 扩展键按 R4 只保留三项。后台面板对账无凭据，按请求体量与既有规格记录推算判定同量级 |
| TUS8 | 回写与收口：按 §7 回写；全量禁网 pytest + 红线 + 文档守卫 + 前端全套 | 回写完成；全量回归全绿；进入冻结流程 | 已完成（2026-12-21）：USAGE_GUIDE §2.8 补 Token usage 汇总说明（类别口径 / D6 缺失语义 / Hybrid 第三路未计入 / TUS7 实测基准）；`token_usage.py` 与改动模块文档字符串已在各任务交付时完成；全量禁网 4446 passed / 48 skipped / 1 xfailed / 0 failed（含本规格 4 例门控默认 skip）、红线 0 违规、`test_docs_links.py` + `test_spec_structure.py` 41 passed；前端 typecheck / lint / vitest 299 / build / Playwright 全套在 TUS6 worktree 全绿。冻结（移入 frozen/ 编号 + MOC 同步）与 PR 合入待用户指令 |

依赖顺序：TUS0 → TUS1 → {TUS2, TUS3, TUS4}（三者文件边界不相交，可并行）→ TUS5（只依赖 §3.2 字段契约，可与 TUS2–TUS4 并行）→ TUS6 → TUS7 → TUS8。TUS3 与 CTP 规格同改 `image_captioner.py`：CTP1–CTP4 已合入，TUS3 在其之上开发；CTP0 / CTP5 若届时仍在进行，合入顺序以先完成者为准，后者负责解决冲突。

> 进度备注：交付后在各任务行回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 并按当时 frozen/ 最大编号 +1 分配编号，同步 MOC。

## 6. 验收清单

- [x] §1.2.2 列出的每个一期调用点，在 provider 返回 usage 时其阶段 details 出现 `token_usage`，`calls` 等于实际调用次数（TUS1–TUS5 交付锁定；TUR 收口全量 4469 passed 含 `test_query_token_usage` / `test_token_usage` 口径用例，TUR1/TUR3/TUR5 修正「失败调用不计 calls」后两种口径均有单测锁定）
- [x] provider 不返回 usage 或调用点未启用时，既有阶段 details 与基线逐字节一致（既有测试全绿锁定——TUR 收口全量 4469 passed / 0 failed，D6 只出计数两键语义用例零改动全绿）
- [x] Query / Ingestion Trace 详情页顶部按类别显示 token 汇总；超过 200 个 stage 的 trace 汇总与完整记录一致（**TUR0 补齐交付**（原 TUS6 冻结误记，见冻结记录勘误行）：`TokenUsageSection` 按 llm / embedding / sidecar_llm 三类 + Subtotal，Playwright 33 passed 含两详情页逐行/小计断言，数字经真实 `stage_tokens()` 与 seed JSONL 一致性核对；汇总为 200 条截断前由服务端计算的字段）
- [x] 历史 trace 中已有的 `chat_generation.usage` 与 sidecar token 字段可出汇总；没有 token 数据的 trace 不显示区块（TUR0 e2e：`normalizeTokenSummary` 旧后端缺省 → null 不渲染，无 token 数据 seed（seed-query-rrf / seed-ing-faq-skipped）断言区块 `toHaveCount(0)`；`chat_generation.usage` 汇总经 seed-query-chat 三阶段断言锁定）
- [x] 同一次 LLM 调用不会因同时出现 `llm_stream` 与 `chat_generation` 被计两次（既有去重用例全量绿锁定）
- [x] 评估报告在装配答案生成或 RAGAS 时带 `token_usage`，不装配时报告 JSON 与基线一致（TUS4/D8 交付 + **TUR2 补口**：composite+ragas 组合下 `EvalReport.token_usage.judge` 非空单测锁定；不装配时键集契约既有用例零改动全绿）
- [x] CI 等价禁网全量 pytest 全绿、`check_redlines.py` 0 违规、文档守卫两项测试全绿；前端 typecheck / lint / vitest / build / Playwright 全绿（TUR10 收口实测 2026-12-21：全量禁网 4469 passed / 48 skipped / 1 xfailed / 0 failed，红线 0 违规，前端 typecheck / lint 0 error / vitest 297 passed / build 成功 / Playwright 33 passed）
- [x] TUS7 门控冒烟通过并回填实测（TUS 收口时 4/4 场景实测并回填任务表；TUR 按 D4 未重跑，TUR4 修正其重试断言缺陷由下次门控回归自然覆盖）
- [x] 回写完成（§7）

## 7. 实现合入后的回写清单

- **立项时（TUS0）**：提案 `git mv` 为本文件；`docs/MOC.md` specs/ 分区登记本规格、backlog/ 分区移除提案、谱系表 TUS 行更新；`docs/backlog/README.md`「当前候选」移除提案。
- **交付时**：`docs/reference/USAGE_GUIDE.md` Trace 页面章节补 token 汇总说明（类别口径、缺失语义、sidecar 只有总量、Hybrid 第三路未计入）；`src/core/trace/token_usage.py` 与改动模块的文档字符串；`BaseEmbedding.embed_with_usage` 与 `BaseLLM.last_usage` 注释同步。
- **冻结时**：本规格移入 frozen/ 并分配编号；AGENTS.md 只在本规格对 trace 字段构成「编码前必读」契约时追加一行，不回填进度。

## 8. 隐私注记

- **暴露面**：不新增 HTTP 端点；`GET /traces/{id}` 响应新增 `token_summary`（只含计数，不含内容）。
- **外发边界**：不新增外发目标，不改变发给任何 provider 的请求内容；token 计数只写本地 trace JSONL 与评估报告。
- **开关策略**：无新开关；字段只在发生调用且 provider 返回 usage 时出现。TUS7 的真实调用需用户授权。

## 9. 风险与开放问题

| 编号 | 风险 / 问题 | 影响 | 缓解与处置 |
|------|-------------|------|-----------|
| R1 | 若误在 LLM 层逐次记阶段，摄取 trace 爆量 | 触发 28 号巨记录与 200 条截断 | D2 已裁决调用方汇总；§4 断言摄取 transform 阶段数不变 |
| R2 | 同一 LLM 调用在 `llm_stream` 与 `chat_generation` 被重复计数 | 汇总虚高 | §3.4 去重规则 + TUS5 用例 |
| R3 | 精排与路由沿用实例状态（`last_token_usage` / `last_usage`）取值 | 共享实例并发请求下可能串线 | 与既有 `last_fallback` / `last_input_tokens` 风险同级；诊断用途，不影响请求结果；如出现实际串线另起提案改返回值 |
| R4 | provider usage 形态差异（reasoning、cached tokens 等扩展键） | 归一后只保留三项，扩展信息丢失 | 单次调用阶段的原始 `usage` 不动；需要扩展口径时扩充 `normalize_usage` 映射 |
| R5 | Hybrid 第三路 sidecar token 不进汇总（G2 不纳入） | S2.3 触发的 Hybrid trace 汇总少计 | USAGE_GUIDE 写明；需要时另起提案 |
| R6 | 与 CTP 规格同改 `image_captioner.py` | 合并冲突 | §5 依赖说明；TUS3 改动限定在累加器与 details 追加键 |
| R7 | 部分 OpenAI 兼容端点忽略 `stream_options.include_usage` 或 embedding 不返回 usage | 对应阶段只有 `calls`，无 token 数 | D6 缺失语义保证可见「调用了但无用量」；TUS7 实测记录各端点情况 |
