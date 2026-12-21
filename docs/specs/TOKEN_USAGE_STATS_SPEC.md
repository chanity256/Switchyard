# LLM Token 用量 Trace 统计提案（token-usage-trace-stats）

> 起源：会话讨论（2026-12-20，非文件来源）。用户先询问是否有必要引入 Langfuse / LiteLLM（结论：均不引入，理由见 §6），随后要求在 Web UI Trace 面板补 token 用量记录与统计模块——各检索链路（Hybrid / Sirchmunk Agentic / PageIndex Longdoc）与各 LLM 调用阶段的 token 消耗可观测。**状态：草案，未立项；方案方向已有建议（§4 分期），D1–D7 待立项裁决。**
>
> 契约依据：[01_DEV_SPEC_frozen.md](../frozen/01_DEV_SPEC_frozen.md)（F1 TraceContext 契约 / B7 LLM 工厂）、[06_WEBUI_CHAT_SPEC_frozen.md](../frozen/06_WEBUI_CHAT_SPEC_frozen.md)（D7 每轮恰好一条 query trace / 帧序）、[07_LOGGING_SPEC_frozen.md](../frozen/07_LOGGING_SPEC_frozen.md)（trace 落盘与 `method`/`provider` 动态渲染）、[28_TRACE_PERF_SPEC_frozen.md](../frozen/28_TRACE_PERF_SPEC_frozen.md)（Trace 详情有界返回 / 前端 StageList）、[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](../frozen/03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md) 与 [19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md](../frozen/19_PAGEINDEX_TREE_RETRIEVAL_SPEC_frozen.md)（sidecar 进程隔离红线与 trace 打点约定）。

## 1. 想法

在不引入 Langfuse / LiteLLM 的前提下，让 Web UI Trace 面板具备 token 用量视角：

1. **记录**：所有真实消耗 LLM token 的调用点，其 token 用量进入既有 trace 阶段（补字段为主，不新增阶段语义）。
2. **统计**：Trace 详情页新增 token 汇总模块——按阶段列出 `llm_call_count` / token 用量（含 sidecar 回传的 `total_llm_tokens`），支持一眼看出「这轮查询/这次摄取各阶段花了多少 token」。
3. **边界**：sidecar 内部每次 LLM 调用的明细（`llm_usages`）本期只做可选透传；BM25 / rerank / fusion 等本地计算无 token 概念，不记录（开销已有 `elapsed_ms`）。

## 2. 已核实的现状（2026-12-20，基于源码）

### 2.1 已经在记录 token 的调用点

| 调用点 | trace 阶段 | 记录内容 | 位置 |
|--------|-----------|---------|------|
| Chat 回答生成（流式） | `llm_stream` | `provider` / `model` / `usage`（OpenAI 兼容 usage；靠 `stream_options.include_usage: true` 拿全量） | `src/libs/llm/openai_llm.py`（`chat_stream` 尾部 record_stage）、`ollama_llm.py` 同构 |
| Chat 回答生成（收尾） | `chat_generation` + trace metadata | `usage`（取自 `llm.last_usage`；空检索短路不带入上一轮的 usage） | `src/core/chat/engine.py` |
| 模式路由（auto 轮次） | `mode_routing` | `input_tokens`（仅输入侧） | `src/core/chat/engine.py` `_route`（取 `router.last_input_tokens`） |
| Sirchmunk Agentic（FAST/DEEP） | `agentic_search` | `llm_call_count` + `total_llm_tokens`（sidecar 响应解析） | `src/mcp_server/tools/agentic_search.py`；converter 另支持 `llm_usages` / `budget_remaining`（`src/libs/agentic_search/converter.py`），**明细未进 trace** |
| PageIndex 树检索（Longdoc） | `tree_search` | `llm_call_count` + `total_llm_tokens` | `src/observability/dashboard/services/chat_retrievers.py`；`src/libs/tree_search/converter.py` 解析 `total_llm_tokens` |

### 2.2 消耗 token 但未记录的调用点（缺口）

| 调用点 | 现状 | 位置 |
|--------|------|------|
| Embedding API（查询侧 dense 召回） | `dense_retrieval` 阶段 details 只有 `top_k` / `hits` / `elapsed_ms` / `preview`；embedding 层完全不解析响应 usage | `src/core/query_engine/dense_retriever.py`、`src/libs/embedding/`（全目录无 usage 字样） |
| Embedding API（摄取侧批量编码） | `batch_processor` / `dense_encoder` 阶段只记批计数与耗时，无 usage | `src/ingestion/embedding/` |
| 查询改写 | `chat_rewrite` 只记 `enabled` / `called` / `rewritten`，无 usage | `src/core/chat/engine.py` `_rewrite` |
| 相关性过滤（话题漂移） | 有 LLM 调用（fail-open），无任何 token 记录 | `src/core/chat/engine.py` |
| 非流式 `BaseLLM.chat()` | **完全不记录阶段**（流式才记 `llm_stream`）；`ChatResponse.usage` 已返回但无人落 trace。评估链路 `AnswerGenerator.generate()` 走的正是这条路 | `src/libs/llm/openai_llm.py` `chat()`、`src/core/chat/answer_generator.py` |
| Vision LLM（图片描述） | `openai_vision_llm.py` 连 usage 都不解析；`transform`（method=image_captioner）details 只有 captioned / degraded / deduped 计数 | `src/libs/llm/openai_vision_llm.py`、`src/ingestion/transform/image_captioner.py` |
| 摄取 LLM transform（chunk_refiner / metadata_enricher） | `transform` details 只有 chunks 进出 / 成功 / 降级计数，无 usage | `src/ingestion/transform/chunk_refiner.py`、`metadata_enricher.py` |

### 2.3 前端与服务层

| 内容 | 现状 | 位置 |
|------|------|------|
| 阶段渲染 | StageList 通用渲染器：`method` / `provider` 渲染成 badge，details JSON 在展开区——stage details 里的 token 字段**现状已可见**（展开后） | `frontend/components/dashboard/StageViews.tsx` |
| 聚合先例 | `stage_timings()` 按阶段聚合 `elapsed_ms`，可对称扩展 token 聚合 | `src/observability/dashboard/services/trace_service.py` |
| 汇总模块 | 无。token 汇总条 / 表格不存在，需新增（本提案唯一的「新 UI 功能」） | — |

### 2.4 结构性边界

- **sidecar 进程边界**：Sirchmunk / PageIndex 的 LLM token 消耗发生在独立进程，主链路拿不到 per-call 明细，只能靠 sidecar 响应回传的汇总字段（现状已覆盖 `total_llm_tokens`）。深挖 per-call 明细属 sidecar 侧改动，不在主仓一期。
- **历史数据**：既有 JSONL 中 Sirchmunk / PageIndex / Chat 主链路的 token 字段历史上就有，统计模块对历史 trace 可直接出数；§2.2 各缺口字段仅新 trace 才有。不做历史迁移（与 28_TRACE_PERF_SPEC「不迁移历史 JSONL」口径一致）。
- **本地模型**：BM25 / cross-encoder rerank / RRF 融合无 API token，不纳入 token 统计；其开销已有 `elapsed_ms` 反映。

## 3. 提案三问

1. **解决了哪个已经观察到的问题？** token 成本不可观测：MRI0 实测 Vision 约 2.0K token/图、PI0.4b 单篇建树 1.1M token，token 是本项目最贵的运行资源，但 Trace 面板只有耗时视角；用户（2026-12-20）明确要求「各阶段主要花费了多少 token，需要记录」。同时 §2.2 的缺口意味着 OpenCode Go 订阅额度池（embedding + vision 共用）的消耗完全无从对账。
2. **是否有更简单、改动更小的方案？** 已评估并否决两条更重的路：引入 Langfuse（自托管需 Postgres + ClickHouse，与文件型存储纪律冲突；SaaS 版把含语料内容的 trace 外发第三方，与 agentic / tree_search 规格隐私声明冲突）；引入 LiteLLM 网关（重依赖替换自建抽象层，且主 venv 不 import litellm 是 `check_redlines.py` 红线，pageindex sidecar 先例）。本提案即最简方案：补字段 + 前端汇总，零新依赖。
3. **如何确认它确实有效？** ① 离线单测：fake LLM / fake embedding 返回带 usage 的响应，断言各阶段 details 字段落位；② 禁网全量 pytest 全绿 + 既有 trace 阶段语义测试不破坏（只增不改）；③ 门控真实冒烟（`RAG_LLM_INTEGRATION=1`）：跑一轮 Chat 三种检索模式 + 一次摄取，核对 trace JSONL 各阶段 token 数与 provider 后台账单同量级；④ 前端 vitest + Playwright（假后端 fixture 加 token 字段）断言汇总模块渲染。

## 4. 方案草案（立项时细化为规格）

### 4.1 一期（建议承诺范围）：主进程内补字段 + 前端汇总

| # | 改动 | 说明 |
|---|------|------|
| T1 | Embedding 层解析 usage | 响应 `usage` 解析进 embed 返回值/实例状态；`dense_retrieval` 阶段 details 增 token 字段（字段命名随 D1） |
| T2 | 非流式 `chat()` 补阶段 | 对称补 `llm_chat` 阶段（`provider` / `model` / `usage`），形态对齐 `llm_stream`；评估链路随之被统计（形态随 D2） |
| T3 | Chat 前置 LLM 调用补 usage | `chat_rewrite`、相关性过滤的 LLM 调用补 token 字段；`mode_routing` 补输出侧 token（现仅 `input_tokens`） |
| T4 | Vision LLM 解析 usage + 摄取 transform 补字段 | `openai_vision_llm` 解析 usage；三个 LLM transform 的 `transform` details 增 usage 汇总；摄取侧 embedding 批次 usage 同步补（T1 复用） |
| T5 | 前端 token 汇总模块 | Trace 详情页新增汇总条/表格（按阶段列 `llm_call_count` / prompt / completion / total token），数据源为既有 stage details；`trace_service` 加 `stage_tokens()` 聚合（对称 `stage_timings()`） |
| T6 | 测试与回写 | 离线单测（fake 注入）+ 门控冒烟 + `USAGE_GUIDE` / MOC 回写 |

原则：**只增字段、不新增阶段语义**（T2 除外，其为新增阶段，需 D2 裁决）；既有阶段 details 既有键逐字节不变，历史消费方（TraceService / 前端 / 既有测试）零感知。

### 4.2 可选增强（数据已在手，差透传）

- Sirchmunk `llm_usages`（每次 LLM 调用的 usage 列表）记入 `agentic_search` 阶段 details，支持从「总计」下钻「每次调用」；PageIndex 侧同法。零 sidecar 改动，仅主仓 converter → trace 字段扩展。

### 4.3 Out of Scope（明确不做）

- **Langfuse / LiteLLM 引入**：理由见 §3 问 2 与 §6；如未来多用户计费需求成熟，走 `team-multiuser-readiness` 台账 T2 的「用量限流 + 账本」方向，不重开本提案。
- **sidecar 内部 per-call 明细的生产化**：需要 sidecar 侧改造与契约 fixture 更新，留待上游需求驱动。
- **成本换算（单价表 / 金额）**：provider 价格易变且部分端点（OpenCode Go 订阅）无单价概念，只统计 token 原始量。
- **历史 JSONL 回填**：不迁移历史 trace。
- **BM25 / rerank / fusion 的 token 记录**：本地计算无 token。

## 5. 待研究问题（立项前需裁决）

| # | 问题 | 说明 |
|---|------|------|
| D1 | token 字段命名与粒度 | 统一 `usage`（整包透传，与 `llm_stream` 现状一致）还是平铺 `prompt_tokens` / `completion_tokens` / `total_tokens`？embedding 侧 provider 返回结构不同，是否统一归一化 |
| D2 | 非流式 `chat()` 补阶段 vs 调用方记 | 新增 `llm_chat` 阶段改动最小但属新阶段语义（涉及既有「流式才有 llm 阶段」的测试口径）；由调用方（评估链路）记则零 LLM 层改动但覆盖不全 |
| D3 | token 汇总口径 | embedding token 与 LLM token 分列还是合并？sidecar `total_llm_tokens` 计入「检索阶段」还是单列「sidecar LLM」？直接影响 T5 表格行列设计 |
| D4 | `llm_usages` 明细是否进一期 | 数据已在响应里，透传成本极低，但会增大 trace JSONL 体积（每调用一条）；28_TRACE_PERF 的有界返回口径是否需要同步核对 |
| D5 | 摄取链路 token 的呈现位置 | 摄取 trace 阶段多、批次数多，汇总按整次摄取聚合还是按 transform 阶段聚合 |
| D6 | usage 缺失的降级语义 | provider 不返回 usage（如部分兼容端点）时字段缺省省略（对齐 PI5「缺失不出键」先例）还是记 `null`；不得因统计需求改变请求行为（`stream_options.include_usage` 已是现状，保持） |
| D7 | 汇总模块的 UI 形态 | Trace 详情页顶部汇总条 vs 阶段列表增列 vs 两者；需读 28_TRACE_PERF_SPEC 前端约束后定 |

## 6. 与既有规格的关系

- **Langfuse / LiteLLM 评估结论（2026-12-20，止于分析）**：两者均不引入。LiteLLM：LLM 可插拔已由 `LLMFactory` + `BaseLLM` 覆盖（openai / azure / ollama / deepseek 全 OpenAI 兼容），litellm 已被刻意圈死在 pageindex sidecar（`check_redlines.py` `no-pageindex-import` 红线 + `test_pageindex_sync.py` / `test_pageindex_md_render.py` 的 `sys.modules` 断言）；Langfuse：自托管部署形态与单机文件型存储纪律冲突（[STORAGE_SCALING_ANALYSIS.md](../analysis/STORAGE_SCALING_ANALYSIS.md)「存储保持文件型，不动」），SaaS 版与 trace 隐私边界冲突，UI 与自建 Trace 页重复。
- **trace / 日志链路**：不动 `persist.py` 落盘格式与按日切分（07_LOGGING_SPEC）；不动 Trace 详情有界返回（28_TRACE_PERF）；不动 D7 每轮一条 trace（06_WEBUI_CHAT_SPEC）。
- **关联提案**：[retrieval-trace-mining_backlog.md](retrieval-trace-mining_backlog.md)（同一 trace 数据源的下游挖掘，正交）；[team-multiuser-readiness_backlog.md](team-multiuser-readiness_backlog.md) T2「用量账本」（多用户计费场景，本提案是其单机前置）。
- **编号建议**：立项时取 frozen/ 最大编号 +1（当前 35），系列前缀建议 `TUS`（Token Usage Stats），已核查与全部既有系列前缀不冲突。

## 7. 流转记录

- 2026-12-20：草案创建。起源为同日会话：先裁决 Langfuse / LiteLLM 均不引入（§6），随后用户要求 Trace 面板补 token 记录与统计；现状核实基于 `src/libs/llm/`、`src/core/chat/engine.py`、`src/libs/agentic_search/`、`src/libs/tree_search/`、`src/ingestion/embedding/`、`src/ingestion/transform/` 与 `frontend/components/dashboard/StageViews.tsx` 源码；D1–D7 待立项裁决。
