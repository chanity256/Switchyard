<!-- 规格定位：38 号 TUS（Token 用量 Trace 统计）与 39 号 TUR（review 修复）冻结后的遗留收口——补齐 Hybrid 第三路 sidecar token、归一扩展口径（cached / reasoning）、评估失败条目用量三处统计缺口，并补跑 TUR 修复后未重跑的门控冒烟。基线：TUS / TUR 已冻结并经 PR #100 / #102 合入 fork/main。本规格只增字段、不改请求行为，沿用 38 号 §3.2 `token_usage` 契约与 D6 缺失语义。 -->

# Token 用量统计遗留收口规格 (TOKEN_USAGE_FOLLOWUPS_SPEC)

> **📌 冻结记录**
>
> - 冻结时间：2026-12-21
> - 完成概要：TUF0–TUF6 全部交付（TUF1 Hybrid 第三路 `agentic_usage` 进 `hybrid` 阶段并归 `sidecar_llm` 汇总、TUF2/TUF3 扩展口径 `cached_prompt_tokens` / `reasoning_tokens` 后端与前端条件两列、TUF4 评估失败条目带 generation 与 judge 已计用量并计入整批合计、TUF5 门控冒烟 5/5 场景非 skip 通过约 18.5K token、TUF6 USAGE_GUIDE §2.8 回写与收口）；干净 worktree 全量禁网 4536 passed / 46 skipped / 1 xfailed 零写污染、红线 0、文档守卫 44 passed、前端 typecheck / lint / vitest 302 / Playwright 35 全绿；验收清单 6/6。
> - 遗留：TUR1 / TUR3 / TUR5 专项路径的真实端点证据未覆盖（本套件场景集不含，由 39 号离线单测锁定，见任务表 TUF5 行）；FU2 重开见 [42_AGENTIC_LLM_USAGES_DETAIL_SPEC_frozen.md](42_AGENTIC_LLM_USAGES_DETAIL_SPEC_frozen.md)（原 agentic-llm-usages-detail 提案，2026-12-22 单文件晋升，同日冻结）

> 版本：0.1 — 立项版（2026-12-21）：由遗留台账审核后晋升；台账勘误 11 项与漏登事项 3 项并入 §1.4，前置决策 D1–D6 待裁决（§1.5）
>
> 起源与决策依据：由 backlog/token-usage-stats-followups_backlog.md 单文件晋升，原文见 git 历史（台账在晋升前一次提交 `33b7958` 中记录了 FU5 清理结果）。台账起源为 [38_TOKEN_USAGE_STATS_SPEC_frozen.md](38_TOKEN_USAGE_STATS_SPEC_frozen.md) §1.4 G2 / §1.5 D4 / §9 R3–R5 与 TUS 交付报告遗留；立项审核另补 [39_TOKEN_USAGE_REVIEW_SPEC_frozen.md](39_TOKEN_USAGE_REVIEW_SPEC_frozen.md) D4（门控冒烟未重跑）。台账三问的答案并入 §1.3
>
> 基线：TUS（38 号）与 TUR（39 号）已冻结，代码经 PR [#100](https://github.com/chanity256/Switchyard/pull/100) / [#102](https://github.com/chanity256/Switchyard/pull/102) 合入 fork/main（`45c91e8` / `3c9bdc0`）；行号以 fork/main `1692279` 为准（分支 `feat/tus-followups` 截至立项只有文档提交，代码与之一致）
>
> 日期：2026-12-21
>
> 关联：[03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md](03_SIRCHMUNK_INTEGRATION_SPEC_frozen.md)（S2.3 第三路、sidecar 进程隔离红线）、[05_SIRCHMUNK_EXTENSION_SPEC_frozen.md](05_SIRCHMUNK_EXTENSION_SPEC_frozen.md)（SX1 telemetry 白名单）、[30_EVALUATION_RAGAS_SPEC_frozen.md](30_EVALUATION_RAGAS_SPEC_frozen.md)（EV3 评估容错语义、H3 五键契约）、[28_TRACE_PERF_SPEC_frozen.md](28_TRACE_PERF_SPEC_frozen.md)（汇总在截断前计算）、[USAGE_GUIDE.md](../reference/USAGE_GUIDE.md) §2.8（Token usage 汇总说明，本规格回写）

## 目录

- 1 项目概述（结论速览、现状实证、决策依据、台账勘误与补充、前置决策）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计
- 4 测试方案
- 5 任务排期与进度
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记
- 9 风险与开放问题
- 10 附录：原台账条目去向与运维记录

模板必备章节 → 本规格章节：文件头注释 → 文件头；版本引言 → 文件头引言块；项目概述 → §1；核心目标与范围 → §2；技术选型与模块设计 → §3；测试方案 → §4；任务排期与进度 → §5；验收清单 → §6；回写清单 → §7；隐私注记 → §8。原台账编号 FU1–FU8 与本规格任务的对应见 §10.1。

## 1. 项目概述

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | TUS 一期留下三处统计缺口：`scripts/query.py --agentic` 触发的 Hybrid 第三路 sidecar token 不进汇总（FU1）；真实 usage 里的缓存命中与推理 token 被归一丢弃（FU3，实测推理 token 可占 completion 一半以上）；评估失败条目丢掉已花的 generation / judge 用量（FU4）。另外 TUR 修复了四处统计口径，但门控真实冒烟没有重跑（39 号 D4） |
| 定位是什么？ | 38 号既有链路的只增扩展：沿用 `token_usage` 契约、D6 缺失语义与 `stage_tokens()` 汇总入口；不新增阶段语义，不改请求行为 |
| 实施范围 | 承诺 TUF1–TUF4、TUF6；门控 TUF5（真实端点冒烟，花 token，需用户授权）；TUF0 为本次规格流转。FU2（`llm_usages` 明细）按 D2 起草建议不做；FU6 是用户手动核对，FU7 保留为风险观察点（§9） |
| 主要代价 | 零新依赖；FU3 触点最多（归一工具、汇总、API schema、前端表格、评估聚合）；trace JSONL 体积基本不变（每个相关阶段最多多两个整数键） |

### 1.2 现状实证（2026-12-21 复核，行号以 `1692279` 为准）

| 台账条目 | 复核结论 | 证据位置 |
|----------|----------|----------|
| FU1 Hybrid 第三路 | `src/` 下没有任何地方向 `HybridSearch` 注入 `agentic_retriever`，第三路只由两个 CLI 注入：`scripts/query.py`（`--agentic`，trace 经 `persist_trace` 落盘）与 `scripts/evaluate.py`（S3 A/B 的 `hybrid+agentic` 模式，trace 不落盘）。Chat、Web API、MCP 工具从不触发第三路。`AgenticRouteAdapter.retrieve()` 接收 `trace` 参数但不记任何阶段，只把响应存进 `last_response`；`hybrid` 阶段触发时只追加 `routes.agentic` 条数与 `agentic_trigger`；`stage_tokens()` 的 sidecar 类只认 `agentic_search` / `tree_search` 两个阶段 | `src/core/query_engine/hybrid_search.py:109`、`261-286`、`325-345`；`src/libs/agentic_search/adapter.py:86-122`；`scripts/query.py:213`、`283-294`、`468`；`scripts/evaluate.py:390`；`src/observability/dashboard/services/trace_service.py:37` |
| FU2 `llm_usages` 明细 | converter 只在缺 `llm_call_count` 时用 `len(llm_usages)` 回退计数，明细本身不进 trace。契约 fixture **已经带** `llm_usages`，但为裁剪形态（每条只有 `total_tokens`）；真实 sidecar 的逐调用形态（是否有 prompt / completion 拆分）在 TUS7 产物里没有留存 | `src/libs/agentic_search/converter.py:77-89`；`tests/fixtures/agentic/contract_response.json`（2 条）、`contract_response_telemetry.json`（3 条） |
| FU3 扩展口径 | `normalize_usage` 只映射三项。真实 usage 的扩展键是**嵌套**的 OpenAI 兼容形态 `prompt_tokens_details.cached_tokens` / `completion_tokens_details.reasoning_tokens`，DeepSeek 原生端点另在顶层回传 `prompt_cache_hit_tokens` / `prompt_cache_miss_tokens`。主仓库 `logs/traces/` 实例：一次调用 completion 3000 里 reasoning 1597、prompt 6617 里 cached 6400。原始 usage 只在 `chat_generation.usage` / `llm_stream.usage` 原样保留，写 `token_usage` 的阶段全部丢弃扩展键。汇总链路的固定三列分布在 `TOKEN_KEYS`（TUR8 单一事实源）、API `TokenSummaryRow`、前端 `TokenUsageSection` | `src/core/trace/token_usage.py:45-104`；`src/libs/llm/openai_llm.py:267`；`src/core/chat/engine.py:421`；`src/api/schemas/traces.py:35-51`；`frontend/components/dashboard/TokenUsageSection.tsx:29-70` |
| FU4 评估失败条目 | `EvalRunner.run` 评估阶段异常分支构造 `QueryEvalResult` 时不传 `token_usage`，即使 `generation_usage` 已在手（生成成功、评估失败的常见情形）。`RagasEvaluator` 只在 `_evaluate_fn` 成功后写 `_last_judge_usage`，异常时累加器里已计的 judge 用量被丢弃；`evaluation` 阶段 details 写在 `try` 之后，异常时不写。检索失败分支没有发生 generation / judge 调用，不涉及 | `src/observability/evaluation/eval_runner.py:285-349`；`src/observability/evaluation/ragas_evaluator.py:258-294` |
| FU5 TUS7 冒烟残留 | **已清理**（2026-12-21，见 §10.2） | — |
| FU6 同量级复核 | 仍待用户在 provider 后台核对，非代码事项 | — |
| FU7 实例状态串线 | 台账列了三处，实际 `last_*` 诊断状态共六处：精排 `last_token_usage` 与 `last_llm_responded`（TUR1 新增）、路由 `last_usage`（含 TUR3 的 `ModeRouterError` 异常路径赋值）、`RagasEvaluator.last_judge_usage`、`CompositeEvaluator.last_judge_usage`（TUR2 聚合）、`AnswerGenerator.last_usage`。Chat 生产路径每轮新建 LLM 实例规避了 `llm.last_usage`；评估按题串行。截至立项未观察到实际串线 | `src/libs/reranker/llm_reranker.py:68-75`；`src/libs/mode_router/base_mode_router.py:64-101`；`src/observability/evaluation/ragas_evaluator.py:165`、`composite_evaluator.py:47-133`；`src/core/chat/answer_generator.py:63`、`160-165`；`src/api/chat_wiring.py:121` |
| FU8 过程记录 | PR #100 / #102 已合入；`git worktree list` 无 TUS worktree，本地与远端均无 `feat/tus-*` 分支；`/tmp/spec-fleet/tus1/`（TUS 编排报告与 TUS7 workspace）仍在；Rex 面板状态无法从仓库核实 | §10.3 |
| （漏登）TUR 后门控冒烟 | 39 号冻结记录「遗留」行写明 TUS7 类门控冒烟按 D4 未重跑、由下次门控回归覆盖，台账未登记。TUR1 / TUR3 / TUR5 改了计数口径，TUR4 改了门控用例自身的重试断言，这些修改都没有经过真实端点验证 | [39_TOKEN_USAGE_REVIEW_SPEC_frozen.md](39_TOKEN_USAGE_REVIEW_SPEC_frozen.md) 冻结记录、§2 D4 |

### 1.3 决策依据（承接台账三问）

1. **解决了哪个已经观察到的问题？** ① 汇总少计：用 `scripts/query.py --agentic` 做第三路验证时，落盘 trace 的 Token usage 区块不含 sidecar 消耗（38 号 R5，USAGE_GUIDE §2.8 已明示）。② 成本口径失真：主仓库 trace 实测 reasoning 1597 / completion 3000、cached 6400 / prompt 6617；推理 token 按输出计费、缓存命中按低价计费，三项归一把两者都抹平了，汇总表无法反映真实花费结构。③ 评估失败条目用量丢失：RAGAS judge 超时或解析异常时，已生成的答案与部分 judge 调用的 token 已经花掉，报告里却是 0。④ TUR 四项修复没有真实端点证据。
2. **是否有更简单、改动更小的方案？** FU1 可以只在 CLI verbose 输出里打印 sidecar token（`scripts/query.py` 现状已有），但 trace 汇总仍少计，Web UI 打开该 trace 看到的数字是错的；本规格只在 `hybrid` 阶段追加两个整数键并加一条汇总映射，已是最小改动。FU3 可以让用户去展开 `chat_generation` 看原始 usage，但写 `token_usage` 的阶段（过滤、改写、精排、摄取 transform、评估）原始包已丢失，无从查看。FU4 可以在文档里注明「失败条目不计用量」，但这让整批合计系统性偏低。FU2 的更简单方案就是不做：sidecar 类已有调用次数与总量，裁剪 fixture 显示的逐调用形态只有 `total_tokens`，明细不带来新信息（D2）。
3. **如何确认它确实有效？** ① 离线单测：fake sidecar / fake LLM 返回带扩展键与 sidecar 汇总的响应，断言 `hybrid` 阶段、各 `token_usage` 阶段与 `stage_tokens()` 落位与求和；未触发第三路、provider 不返回扩展键时 details 与基线逐字节一致。② 评估：注入在 judge 中途抛错的 evaluate_fn，断言失败条目带 generation 与已计的 judge 用量。③ 禁网全量 pytest、前端三件套与 Playwright 全绿。④ 门控 TUF5：重跑 TUS7 四场景（覆盖 TUR 口径修正）+ 一次 `scripts/query.py --agentic`，核对第三路 sidecar token 与扩展键在真实 trace 中出现。

### 1.4 台账勘误与漏登事项（审核结论，并入本规格）

| # | 台账原文 | 勘误 / 补充 | 落点 |
|---|----------|-------------|------|
| E1 | FU1「S2.3 触发 Hybrid 第三路时……汇总少计」（未限定入口） | 第三路只由 `scripts/query.py --agentic` 与 `scripts/evaluate.py` 的 `hybrid+agentic` 模式注入；Chat / Web API / MCP 从不触发。后者 trace 不落盘，实际受影响的只有 `query.py --agentic` 的落盘 trace | §1.2、TUF1 |
| E2 | FU1「`stage_tokens` 映射进 `sidecar_llm`」（隐含沿用 `token_usage` 字段） | `stage_tokens()` 只对 llm / embedding 类读 `token_usage`，sidecar 类读 `llm_call_count` / `total_llm_tokens`；`hybrid` 阶段要单独加映射，字段形态需裁决（D1）。另：adapter 收到 trace 但不记阶段，取值只能经 `last_response` | D1、§3.2 |
| E3 | FU2「需 sidecar 契约 fixture 更新」 | 两个契约 fixture 已含 `llm_usages`；缺的是真实逐调用形态的证据（fixture 为裁剪形态，每条只有 `total_tokens`） | D2 |
| E4 | FU3「DeepSeek usage 含 `cached_tokens` / `reasoning_tokens` 扩展键」 | 两键嵌套在 `prompt_tokens_details` / `completion_tokens_details` 下（OpenAI 兼容形态）；DeepSeek 原生端点另有顶层 `prompt_cache_hit_tokens`。映射须同时处理嵌套形态与原生别名 | D3、§3.3 |
| E5 | FU3「同步前端汇总列」 | 触点不止前端：`UsageAccumulator` / `TOKEN_KEYS`（TUR8 单一事实源）、`stage_tokens()`、API `TokenSummaryRow` / `TokenSummary`、前端 normalize 与表格、`EvalReport` 聚合键序、USAGE_GUIDE | TUF2、TUF3 |
| E6 | FU3「单次调用阶段原始 `usage` 已原样保留」 | 只有 `chat_generation` 与 `llm_stream` 两个阶段保留原始包；USAGE_GUIDE §2.8「单次调用的原始 usage……在阶段 details 原样保留」同样过度概括 | §7 回写 |
| E7 | FU4 来源「TUS4 交付报告」 | 该报告在 `/tmp/spec-fleet/tus1/reports/`，不在仓库内，随时可能丢失；本规格 §1.2 直接记录代码事实，不再引用报告 | §1.2 |
| E8 | FU4「token 已花的场景由 trace details 侧 judge 累加覆盖不到」 | 实际丢失两部分：已在手的 generation 用量（失败分支直接不传），以及 judge 累加器里已计的部分用量（只在成功后取出）；trace 侧 `evaluation` 阶段异常时也不写 | D4、§3.4 |
| E9 | FU4「如需推进另起提案」 | 本次晋升即推进，措辞作废 | — |
| E10 | FU7 只列三处实例状态 | 实际六处（§1.2），含 TUR1 / TUR2 / TUR3 新增或扩展的取值路径与 `AnswerGenerator.last_usage` | §9 R1 |
| E11 | FU8「worktree 与子分支清理、Rex 面板关闭待 PR 合入后进行」 | PR 已合入，worktree 与分支已清理；`/tmp/spec-fleet/tus1/` 仍在（含 FU5 的源 workspace） | §10.3 |
| G1 | 台账未登记 | 39 号 D4：TUR 修复后门控冒烟未重跑（§1.2 末行） | TUF5 |
| G2 | 台账未登记 | 台账起源只写 38 号；39 号冻结记录「遗留」同样指向本台账，起源补 39 号 | 版本引言 |
| G3 | 台账未登记 | USAGE_GUIDE §2.8 的「Hybrid 第三路未计入」说明在 TUF1 交付后失效，需同步回写 | §7 |

### 1.5 前置决策（待裁决）

| 编号 | 决策 | 当前状态 | 起草建议 |
|------|------|----------|----------|
| D1 | FU1 的字段形态与取值方式 | 已裁决（2026-12-21）：采纳起草建议（`agentic_usage` 子字典 + 残留比对） | 第三路触发且拿到响应时，在 `hybrid` 阶段 details 追加 `agentic_usage: {"llm_call_count": int, "total_llm_tokens": int}`（沿用 sidecar 原生键，值缺失不出键，两键都缺时整键不写）；`stage_tokens()` 对 `hybrid` 阶段读该子字典，归入 `sidecar_llm` 类，行的 stage 记 `hybrid`。取值读 `self._agentic_retriever.last_response`（adapter 每个 `HybridSearch` 一份，CLI 单线程），每次 `search` 前不清空会串到上一次，须在触发前记下旧引用并比对，或改为 retrieve 前置空。替代方案：写成 `token_usage` 形态（`calls` / `total_tokens`）——会被归入 llm 类，与 D3（38 号）三类口径冲突 |
| D2 | FU2 `llm_usages` 明细是否进 trace | 已裁决（2026-12-21）：确认不做 | **不做**，移入 Out of Scope。sidecar 类已有调用次数与总量；fixture 显示的逐调用形态只有 `total_tokens`，透传不增加信息却按调用次数增大 JSONL。重开条件：TUF5 门控顺带抓取一次真实响应，若逐调用含 prompt / completion 拆分且用户需要，再按章节追加任务。替代方案：做，默认关闭的 `agentic_search.trace_llm_usages` 开关 |
| D3 | FU3 扩展键命名、口径与展示 | 已裁决（2026-12-21）：采纳起草建议（两个可选扩展键，不计入 total） | 归一结构增两个**可选**键：`cached_prompt_tokens` ← `prompt_tokens_details.cached_tokens` / `prompt_cache_hit_tokens`；`reasoning_tokens` ← `completion_tokens_details.reasoning_tokens`。两者分别是 prompt / completion 的子集，**不计入** `total_tokens`、不改既有三键的值；provider 不返回时不出键。`TOKEN_KEYS` 保持三项（TUR8 同源断言与既有输出不变），另立 `EXTENSION_TOKEN_KEYS`。API 两字段可选；前端只在 `token_summary` 中任一行出现扩展键时追加两列，否则表格与现状一致 |
| D4 | FU4 失败条目带哪些用量、是否计入整批合计 | 已裁决（2026-12-21）：采纳起草建议（带 generation + judge 已计部分，计入整批合计） | 评估阶段失败的条目带已在手的 generation 用量与 judge 已计部分（`RagasEvaluator` 在 `finally` 中取出累加器结果写 `_last_judge_usage`）；`QueryEvalResult.to_dict()` 仍只在有值时出 `token_usage` 键（H3 五键 + EV3 先例不变）。整批合计 `EvalReport.token_usage` 计入失败条目（花掉的就是花掉的），在 USAGE_GUIDE 注明。`evaluation` 阶段异常时仍不写（评估 trace 不落盘，补写不可见） |
| D5 | FU6 / FU7 的处置 | 已裁决（2026-12-21）：确认不建任务、不改代码（FU6 用户待办、FU7 留 R1 观察） | FU6 不建任务，保留为用户待办（§10.2）；FU7 不改代码，作为风险 R1 保留观察，出现实际串线再按章节追加任务改返回值传递 |
| D6 | TUF5 门控范围与预算 | 已裁决（2026-12-21）：TUF5 本轮执行，用户已授权（预算上限 3 万 token） | 重跑 TUS7 四场景（Hybrid Chat / Agentic FAST / Longdoc / 带判型 Captioner 摄取）+ 一次 `scripts/query.py --agentic`（强制触发第三路）；预算与 TUS7 同量级（TUS7 四场景合计约 15K token），上限 3 万 token。顺带记录一次 sidecar 原始响应的 `llm_usages` 形态（供 D2 重开判断，不入库原文） |

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| 流转 | 规格立项 | 承诺（TUF0） | 台账单文件晋升为本规格；MOC / backlog README / 冻结规格引用同步 |
| 查询侧 | Hybrid 第三路 sidecar token（FU1） | 承诺（TUF1，按 D1） | 第三路触发时 `hybrid` 阶段记 sidecar 汇总，`stage_tokens()` 归入 `sidecar_llm` |
| 基础 | 归一扩展口径（FU3 后端） | 承诺（TUF2，按 D3） | `normalize_usage` / `UsageAccumulator` / `stage_tokens()` / API schema 支持 `cached_prompt_tokens` 与 `reasoning_tokens` |
| 前端 | 扩展口径展示（FU3 前端） | 承诺（TUF3，按 D3） | `TokenUsageSection` 在有扩展键时追加两列，旧后端与无扩展键 trace 展示不变 |
| 评估 | 失败条目用量（FU4） | 承诺（TUF4，按 D4） | 评估阶段失败的条目带 generation 与 judge 已计用量，整批合计口径写明 |
| 验证 | 门控真实冒烟（G1 + 本规格新字段） | 门控（TUF5，需用户授权花 token，按 D6） | 覆盖 TUR 口径修正与 TUF1 / TUF2 新字段的真实端点证据 |
| 收口 | 回写与冻结准备 | 承诺（TUF6） | USAGE_GUIDE / MOC 回写，全量回归 |

### 2.2 Out of Scope（明确不做）

- **FU2 `llm_usages` 逐调用明细**（D2 起草建议）：不增信息、增大 JSONL；重开条件见 D2。
- **FU6 provider 后台用量复核**：需要用户的后台凭据，属用户手动事项（§10.2）。
- **FU7 实例状态改返回值传递**：未观察到实际串线，保留为风险观察点（§9 R1）。
- **`scripts/evaluate.py` S3 A/B 报告里的第三路 sidecar token**：该脚本 trace 不落盘，报告已有自己的 agentic 统计口径（03 号 S3）；TUF1 只保证 trace 汇总正确。
- **Evaluation 页面展示 token**：38 号 D8 一期只进报告数据的裁决不变。
- **扩展键计入 total 或换算金额**：缓存命中与推理 token 只做子集展示，不改变 `total_tokens`，不做单价换算（38 号 §2.2 口径）。
- **跨 trace 统计、历史 JSONL 回填**：沿用 38 号 §2.2。
- **改变请求行为**：不新增请求参数，不改重试、降级与失败语义；FU4 只改报告字段，不改单条失败隔离语义。
- **改动既有键与阶段名**：既有 details 键与三项 token 键的值逐字节不变。

## 3. 技术选型与模块设计

### 3.1 运行架构

```
scripts/query.py --agentic
   └─ HybridSearch.search(trace)
        ├─ 第三路触发 → AgenticRouteAdapter.retrieve() → last_response.{llm_call_count,total_llm_tokens}
        └─ record_stage("hybrid", details += agentic_usage)            [TUF1，仅触发时]

provider usage（三项 + prompt_tokens_details / completion_tokens_details / prompt_cache_hit_tokens）
   └─ normalize_usage → TokenUsage（三项 + 可选 cached_prompt_tokens / reasoning_tokens） [TUF2]
        └─ UsageAccumulator → 各阶段 details.token_usage（扩展键仅在出现时写）

EvalRunner：评估阶段异常 → QueryEvalResult(error=…, token_usage=generation + judge 已计部分) [TUF4]

GET /traces/{id}
   └─ TraceService.stage_tokens(record)：hybrid.agentic_usage → sidecar_llm；扩展键逐类累加 [TUF1/TUF2]
        └─ TokenSummary（扩展字段可选）→ TokenUsageSection（有扩展键才加两列）         [TUF3]
```

### 3.2 FU1：Hybrid 第三路（TUF1）

- 位置：`HybridSearch.search` 第三路分支（`hybrid_search.py:261-286`）与 details 组装（`325-345`）。
- 取值：触发且 `retrieve` 正常返回后读 adapter 的 `last_response`；为避免读到上一次请求的残留，`retrieve` 调用前记下 `last_response` 的身份并在调用后比对（或在 adapter 侧 retrieve 开头置空，二选一在实现时定，须有单测锁定「上一次残留不串入」）。
- 写入：仅 `triggered` 且拿到本次响应时追加 `details["agentic_usage"]`；第三路失败（降级）时不写（sidecar 无响应，无从得知用量）。未触发时 details 与基线逐字节一致（既有测试语义）。
- 汇总：`stage_tokens()` 增一条来源规则：`hybrid` 阶段存在 `agentic_usage` 时按 sidecar 类读两键出一行，method 沿用阶段 method（`hybrid_search`）。

### 3.3 FU3：扩展口径（TUF2、TUF3）

- `normalize_usage`：在既有三项之外按别名优先级取 `cached_prompt_tokens`（`prompt_tokens_details.cached_tokens` → `prompt_cache_hit_tokens`）与 `reasoning_tokens`（`completion_tokens_details.reasoning_tokens`）；非 `int` / `bool` 丢弃；只有扩展键、没有三项中任何一项时仍返回 `None`（扩展键不能单独构成用量）。
- `UsageAccumulator`：扩展键与三项同样逐键累加，`to_details()` 只输出累加到的键，顺序为三项在前、扩展键在后。
- `TOKEN_KEYS` 不变（三项）；新增 `EXTENSION_TOKEN_KEYS = ("cached_prompt_tokens", "reasoning_tokens")` 并入 `__all__`，`trace_service` / `ragas_evaluator` / `composite_evaluator` / `eval_runner._aggregate_token_usage` 从同一模块导入（延续 TUR8 单一事实源）。
- `stage_tokens()`：`chat_generation` / `llm_stream` 的原始 usage 经 `normalize_usage` 后即带扩展键；`token_usage` 阶段直接读；行与类别小计按键累加。
- API：`TokenSummaryRow` / 类别小计模型增两个 `int | None = None` 字段。
- 前端：`normalizeTokenSummary` 接受可选扩展字段；`TokenUsageSection` 在任一行出现扩展键时追加 `Cached` / `Reasoning` 两列，缺失单元格显示 `-`。

### 3.4 FU4：评估失败条目（TUF4）

- `RagasEvaluator.evaluate`：把 `_merge_judge_details` 与 `_last_judge_usage` 赋值移入 `finally`（累加器复位之前），异常时也能取出已计部分；成功路径结果不变。
- `CompositeEvaluator`：成员异常时其 `last_judge_usage` 现为「本轮不计」（TUR2 注释）；D4 裁决采纳后改为读取已计部分，需同步改注释与单测。
- `EvalRunner.run` 异常分支：`token_usage=_case_token_usage(generation_usage, getattr(self._evaluator, "last_judge_usage", None))`。
- 整批合计按 D4 计入失败条目（`_aggregate_token_usage` 已遍历全部 `per_query`，失败条目带值后自然计入）。

### 3.5 选型理由（相对被否掉的方案）

| 方案 | 做法 | 否决理由 |
|------|------|----------|
| adapter 自记 `agentic_search` 阶段 | `AgenticRouteAdapter.retrieve` 用传入的 trace 记一个 `agentic_search` 阶段 | 与 MCP 工具同名阶段的 details 契约（证据、来源文件等）不同形，Query Traces 页 Agentic 指标卡会误读；新增阶段语义违反 38 号「不新增阶段语义」 |
| `hybrid` 阶段写 `token_usage` | 复用 llm / embedding 类字段 | `stage_tokens()` 会把它归入 llm 类，破坏 38 号 D3 三类分列 |
| 扩展键计入 total | `total_tokens` 改为含 cached / reasoning | 两者是 prompt / completion 的子集，计入会重复计数，且改变既有键的值 |
| 扩展键并入 `TOKEN_KEYS` | 四项 / 五项统一循环 | 改变 `to_details()` 与汇总的固定三键输出，破坏 TUR8 同源断言与既有逐字节断言 |
| 失败条目另起 `failed_token_usage` 键 | 与成功条目分开 | 增加报告字段且语义重复；用量的归属是「这一题」，与成败无关 |

## 4. 测试方案

- **离线确定性测试**（零网络、零真实模型，fake 一律注入）：
  - TUF1：`test_hybrid_search` 相关文件追加：fake agentic retriever 带 `last_response`（含 / 不含两键）时 `agentic_usage` 落位；第三路失败降级时不写；上一次残留不串入；未触发时 details 与基线逐字节一致。`test_trace_token_summary.py` 追加 `hybrid` 来源规则（有 / 无 `agentic_usage`）。
  - TUF2：`test_token_usage.py` 追加：嵌套形态、DeepSeek 原生别名、非法值丢弃、只有扩展键返回 `None`、扩展键不计入 total、累加与键序、并发累加确定；既有三项用例零改动全绿。`test_trace_token_summary.py` 追加扩展键汇总；`test_api_traces` 相关断言追加可选字段。
  - TUF3：vitest 覆盖 normalize 扩展字段兼容与表格列条件渲染（无扩展 / 部分行有扩展）；`tests/e2e_web/fake_api_server.py` 种子 trace 追加一条带扩展键的记录，Playwright 断言两列出现，旧 seed 两列不出现。
  - TUF4：`test_ragas_evaluator.py` 注入在 judge 中途抛错的 evaluate_fn，断言 `last_judge_usage` 为已计部分；`eval_runner` 测试断言失败条目带 generation 与 judge 用量、`to_dict()` 无用量时键集合与既有一致、整批合计计入失败条目；`composite_evaluator` 测试按 D4 更新预期并说明。
  - 新增测试只追加文件或用例；TUF4 若触及 TUR2「失败成员本轮不计」既有断言，属裁决带来的预期变更，单独列明。
- **真实依赖冒烟（门控，默认跳过）**：TUF5 复用 `tests/e2e/test_token_usage_integration.py`（`RAG_TOKEN_USAGE_INTEGRATION=1`，`RAG_PROJECT_ROOT` 隔离 workspace），追加 `scripts/query.py --agentic` 场景；断言 `hybrid.agentic_usage` 存在且为正、DeepSeek 阶段出现扩展键、汇总与各阶段之和一致；全部 skip 不算通过。
- **全量回归**：CI 等价禁网 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1 --forbid-repo-writes`、`python scripts/check_redlines.py` 0 违规、`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 全绿；前端 `npm run typecheck && npm run lint && npm test`、`npm run build` 后 `npm run e2e`。
- **既有测试语义（本规格不得破坏）**：
  - `hybrid` 阶段：未触发第三路时 details 与基线逐字节一致。
  - 38 号 §3.2 / D6：`token_usage` 计数口径、缺失只出计数两键、无调用不写键；TUR1 / TUR3 / TUR5 口径用例。
  - TUR8：`TOKEN_KEYS` / `token_int` 同源 `is` 断言。
  - `QueryEvalResult.to_dict()` H3 五键 + EV3 `answer` 与 TUS4 `token_usage` 条件键契约。
  - `test_trace_detail_bounds.py`：汇总在 200 条截断前计算。
  - 前端旧后端缺省兼容（`normalize.test.ts`、TUR0 的 `toHaveCount(0)` 断言）。

## 5. 任务排期与进度

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| TUF0 | 规格流转：台账 `git mv` 为本文件（先纯移动提交，再改写提交）；MOC backlog/ 分区移除、specs/ 登记、谱系表新增 TUF 行并更新 TUS / TUR 行「后续」链接；backlog README「当前候选」移除；38 / 39 号冻结规格指向台账的链接改指本规格 | `test_docs_links.py`、`test_spec_structure.py` 全绿；backlog/ 下不再有该台账 | 已完成（2026-12-21）：纯移动 `c4c6382` + 改写提交；MOC / backlog README / 冻结规格引用同步 |
| TUF1 | Hybrid 第三路 sidecar token（按 D1） | §4 TUF1 用例全绿；未触发时 `hybrid` details 逐字节不变 | 已完成（2026-12-21）：残留防护用 last_response 身份比对（adapter 未改）；新增 13 例全绿（含带残留态逐字节一致用例），相邻回归 193 passed、红线 0；报告 `logs/reviews` 外留存 `/tmp/spec-fleet/tuf1/reports/TUF1.md` |
| TUF2 | 归一扩展口径后端（按 D3） | §4 TUF2 用例全绿；无扩展键时 `token_usage` 与 `token_summary` 输出逐字节不变 | 已完成（2026-12-21）：嵌套优先 → 原生别名兜底保证幂等；`EXTENSION_TOKEN_KEYS` 入 `__all__`，trace_service / evaluation 三处统一导入（TUR8 断言零改动全绿）；新增 20 例，合并态 240 passed、红线 0；Fix-Rounds 1（API schema 可选字段致三处契约断言补 None 占位，规格 §4 明文允许，报告单独列明）；报告 `/tmp/spec-fleet/tuf1/reports/TUF2.md` |
| TUF3 | 扩展口径前端（按 D3） | vitest / Playwright / typecheck / lint / build 全绿；无扩展键 trace 表格与现状一致 | 已完成（2026-12-21）：条件两列 Cached / Reasoning（缺失显 `-`，不参与 Total）；假后端新增 `seed-query-chat-ext`（token_usage 直写 + 嵌套原始 usage 两路径覆盖）；vitest 302 passed、Playwright 35 passed（33 既有 + 2 新）、typecheck / lint / build 全绿、`tests/e2e_web` 3 passed（out 已构建非 skip）；Fix-Rounds 0；计划外 `frontend/lib/types.ts` 纯类型层可选字段（报告声明）；报告 `/tmp/spec-fleet/tuf1/reports/TUF3.md` |
| TUF4 | 评估失败条目用量（按 D4） | §4 TUF4 用例全绿；无用量时报告 JSON 与基线一致 | 已完成（2026-12-21）：`_merge_judge_details` / `_last_judge_usage` 移入 finally；composite 失败成员已计部分照常聚合（TUR2 三条既有断言按 D4 变更，报告单独列明）；目标 111 + 相邻 86 passed、红线 0；报告 `/tmp/spec-fleet/tuf1/reports/TUF4.md` |
| TUF5 | 门控真实冒烟（需用户授权花 token，按 D6） | 冒烟用例非 skip 通过；TUR 口径修正与 TUF1 / TUF2 新字段在真实 trace 中出现；实测数据回填本行 | 已完成（2026-12-21）：5/5 场景非 skip 通过（场景 ⑤ 重跑 1 次，`RAG_LOG_ROOT` 叠加为测试自身 bug，断言未削弱）；实测约 18.5K token（上限 3 万）；TUF1 `hybrid.agentic_usage`（llm_call_count=2 / total_llm_tokens=2605，汇总 sidecar_llm 行逐值一致）与 TUF2 扩展键（嵌套 + DeepSeek 原生别名双形态，如 chat_generation cached 512 / reasoning 47，不计入 total）真实 trace 证据落位；TUR1 / TUR3 / TUR5 专项路径不在本套件场景集（rerank=none / mode_router 关 / 无评估场景），由 39 号离线单测锁定，如实记录；`llm_usages` 逐调用形态证实含 prompt / completion 拆分（D2 重开前提成立，待用户裁决）；sidecar 已回收、8584/8585 端口释放；报告 `/tmp/spec-fleet/tuf1/reports/TUF5.md` |
| TUF6 | 回写与收口：按 §7 回写；全量禁网 pytest + 红线 + 文档守卫 + 前端全套 | 回写完成；全量回归全绿；进入冻结流程 | 已完成（2026-12-21）：USAGE_GUIDE §2.8 回写（第三路计入口径 G3 / 原始 usage 限定两阶段 E6 / 扩展键与失败条目合计口径）；`token_usage.py` 模块 docstring 已随 TUF2 同步；干净 worktree 全量禁网 **4536 passed / 46 skipped / 1 xfailed / 1 warning（192.9s）** 零写污染（首跑 1 条 `-shm` 违规经逐用例归因排查：系先前无守卫局部运行在 worktree 残留的 `data/db` 状态，清空后干净复跑零违规、无任何用例写 `data/`；首跑计数行缺失系命令 `-q` 与 `addopts` 叠成 `-qq` 的运行方式失误，非代码问题）；红线 0；文档守卫 44 passed；前端 typecheck / lint / vitest 302 passed / Playwright 35 passed；冻结流程待用户指令 |

依赖顺序：TUF0 → {TUF1, TUF2, TUF4}（文件边界不相交，可并行；TUF2 与 TUF4 都改 `ragas_evaluator.py`，TUF2 只改导入，合入顺序以先完成者为准）→ TUF3（依赖 TUF2 的 API 字段）→ TUF5 → TUF6。

> 进度备注：交付后在各任务行回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 并按当时 frozen/ 最大编号 +1 分配编号，同步 MOC。

## 6. 验收清单

- [x] `scripts/query.py --agentic` 触发第三路的落盘 trace，Token usage 区块出现 `hybrid` 的 `sidecar_llm` 行；未触发时 `hybrid` details 与基线逐字节一致（TUF5 场景 ⑤ 实测 + TUF1 用例）
- [x] provider 回传缓存命中或推理 token 时，对应阶段 `token_usage` 与汇总表出现 `cached_prompt_tokens` / `reasoning_tokens`，`total_tokens` 不变；不回传时输出与基线逐字节一致（TUF5 场景 ①③④ 实测 + TUF2 用例）
- [x] 评估阶段失败的条目在 generation 或 judge 发生过调用时带 `token_usage`，整批合计口径与 USAGE_GUIDE 一致；无用量时报告 JSON 与基线一致（TUF4 用例）
- [x] TUF5 门控冒烟通过并回填实测（5/5 场景非 skip，约 18.5K token；TUR1 / TUR3 / TUR5 专项路径不在本套件场景集，由 39 号离线单测锁定，任务表已如实记录）
- [x] CI 等价禁网全量 pytest 全绿、`check_redlines.py` 0 违规、文档守卫两项测试全绿；前端 typecheck / lint / vitest / build / Playwright 全绿（4536 passed / 46 skipped / 1 xfailed 零写污染；前端 302 + 35 passed）
- [x] 回写完成（§7）

## 7. 实现合入后的回写清单

- **立项时（TUF0）**：台账 `git mv` 为本文件；`docs/MOC.md` 分区与谱系表同步；`docs/backlog/README.md` 移除台账；38 / 39 号冻结规格中指向台账的链接改指本规格（仅链接目标与括注，不改冻结正文）。
- **交付时**：`docs/reference/USAGE_GUIDE.md` §2.8 Token usage 段——删除「Hybrid 第三路未计入」并改写为计入口径（TUF1）；「单次调用的原始 usage 在阶段 details 原样保留」改为只限 `chat_generation` / `llm_stream`，补扩展键口径（TUF2，E6）；补评估失败条目计入整批合计的说明（TUF4）。`token_usage.py` 模块文档字符串同步 D3 口径。
- **冻结时**：本规格移入 frozen/ 并分配编号；AGENTS.md 38 号条目已覆盖 trace token 字段改动的必读要求，本规格冻结时只在该条目末尾补注「遗留收口见本规格」，不新增条目、不回填进度。

## 8. 隐私注记

- **暴露面**：不新增 HTTP 端点；`GET /traces/{id}` 的 `token_summary` 只多两个可选计数字段。
- **外发边界**：不新增外发目标，不改变发给任何 provider 或 sidecar 的请求内容；TUF5 的真实调用需用户授权，抓取的 sidecar 原始响应只用于形态判断，不入库原文。
- **开关策略**：无新开关；字段只在发生调用且 provider / sidecar 回传对应数据时出现。

## 9. 风险与开放问题

| 编号 | 风险 / 问题 | 影响 | 缓解与处置 |
|------|-------------|------|-----------|
| R1 | 实例状态取值路径并发串线（原台账 FU7，六处见 §1.2） | 共享实例并发请求下可能串读用量，诊断用途、不影响请求结果 | 沿用既有 `last_fallback` / `last_input_tokens` 先例；TUF1 读 adapter `last_response` 同属此类，按 §3.2 做残留比对；出现实际串线再按章节追加任务改返回值传递 |
| R2 | 扩展键是 prompt / completion 的子集，汇总或前端误把它们加进总量 | 汇总虚高 | D3 明定不计入 total；TUF2 单测断言 total 不变 |
| R3 | D4 让整批合计计入失败条目，评估报告消费方看到的合计变大 | 与历史报告不可直接对比 | USAGE_GUIDE 注明口径变更日期；`QueryEvalResult.error` 仍标识失败条目，可自行剔除 |
| R4 | 不同 OpenAI 兼容端点的扩展键位置不一（嵌套 / 顶层 / 不回传） | 部分端点不出扩展键 | 别名映射 + 缺失不出键；TUF5 记录各端点实测情况 |
| R5 | 过程证据在 `/tmp/spec-fleet/` 下，系统清理后丢失 | 无法回查 TUS 编排报告 | 本规格已把需要的事实写进 §1.2；是否归档或删除 `/tmp/spec-fleet/tus1/` 由用户决定（§10.3） |

## 10. 附录：原台账条目去向与运维记录

### 10.1 条目去向

| 原台账编号 | 内容 | 本规格落点 |
|------------|------|-----------|
| FU1 | Hybrid 第三路 sidecar token 进汇总 | TUF1（D1） |
| FU2 | Sirchmunk `llm_usages` 逐调用明细进 trace | Out of Scope（D2 起草建议，重开条件见 D2） |
| FU3 | `normalize_usage` 扩展口径 | TUF2 + TUF3（D3） |
| FU4 | 评估失败条目携带 `token_usage` | TUF4（D4） |
| FU5 | TUS7 冒烟残留 `tus7-long` 树 | 已清理（§10.2） |
| FU6 | TUS7「同量级」结论待 provider 后台复核 | 用户待办（§10.2，D5） |
| FU7 | 实例状态并发串线观察点 | §9 R1（D5） |
| FU8 | 编排过程记录 | §10.3 |
| —（漏登） | TUR 后门控冒烟未重跑 | TUF5（G1） |

### 10.2 运维与对账记录

- **FU5（已清理，2026-12-21）**：TUS7 门控冒烟经 `pageindex_sync --collection tus7-long` 建树，样本以 `chinese_technical_doc_1.pdf`（上游同名不去重）存入主仓库 pageindex storage，源文件路径指向 `/tmp/spec-fleet/tus1/tus7-workspace`。用户裁决清理：全量模式 `pageindex_sync.py --purge-orphans` 走 [33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md](33_PAGEINDEX_FOLLOWUPS_SPEC_frozen.md) D3 / D4 正规入口——对账删除 `tus7-workspace` 树映射 `deleted=1`，孤儿 doc `pi-b2c6edff11f24cc18bb47d085c0bb053` trash 备份后回收 `removed_doc_ids=1 failed=0`，备份 `data/db/pageindex/trash/20261221-204557`；`added=0 rebuilt=0` 零 token，fixture 同 hash 正版树与共享派生 PDF 未动，清理后 docs = records = 28。trash 备份不自动清理，确认无需恢复后由用户手动删除。
- **FU6（用户待办）**：无 DeepSeek / OpenCode 后台用量面板凭据，TUS7 的「同量级」判定按请求体量与既有规格记录推算（usage 的 `prompt_cache_hit_tokens` 有值佐证真实计量口径）；建议用户在 provider 后台复核一次。TUF5 执行后可同时对照两次冒烟的时间窗。

### 10.3 TUS 编排过程记录（原 FU8，留档，非代码事项）

- 三个 worker 在 fix_mode 期间为修改**自己新建**的测试文件（均为新用例自身笔误，非既有断言）临时移除过 `fix_mode` 标记后恢复（TUS4 1 次、TUS-INT 4 轮、TUS7 2 次）；严格按 SD3.7 应停下报告。TUS6 在 test_guard 拦截时正确停下询问（主会话裁决为基线问题而非 fixture 笔误）。
- TUS6 期间 `frontend/node_modules` 软链触发 Turbopack panic（`Symlink node_modules could not be resolved`），主会话换 APFS 克隆解决；后续 worktree 前端任务建议直接克隆或 `npm ci`。
- 收尾状态（2026-12-21 复核）：PR #100 / #102 已合入 fork/main；TUS worktree 与本地 / 远端 `feat/tus-*` 分支均已不存在；`/tmp/spec-fleet/tus1/`（编排报告、日志与 TUS7 workspace）仍在，是否删除待用户决定；Rex 面板状态无法从仓库核实。
