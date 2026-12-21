<!-- 定位：TUS 系列（38 号冻结规格）PR review 10 条发现的修复规格；冻结规格正文不回写任务，全部修复在本规格立项执行；交付声明勘误按 D3 落 38 号冻结记录头。 -->

# Token 用量 Review 修复规格（TUR）

> **📌 冻结记录**
>
> - 冻结时间：2026-12-21
> - 完成概要：TUR0–TUR10 全部交付——TUR0 补 TUS6 前端（`normalizeTokenSummary` / `TokenUsageSection` / 两详情页接入 / fake seed / vitest 297 passed 含新增 7 用例 / build 成功 / Playwright 33 passed 含新增 4 用例 / e2e_web 3 passed，汇总数字经真实 `stage_tokens()` 与 seed JSONL 一致性核对）；TUR1 rerank internal fallback 且 LLM 未响应不计 `calls`（`last_llm_responded` 区分两路径）；TUR2 `CompositeEvaluator` 聚合子级 `last_judge_usage`（judge 桶不再静默丢失）；TUR3 mode router 解析失败经 `ModeRouterError.usage` 保留记账；TUR4 TUS7 门控重试断言按成功 attempt `trace_id` 过滤（按 D4 未重跑门控）；TUR5 ragas `embed_query` 回退路径计数顺序修正；TUR6 台账编号 36→38 勘误；TUR7 38 号冻结记录头勘误行 + §6 九项按实测勾选；TUR8 token helper 单一事实源（`TOKEN_KEYS` / `token_int` 公开导出，三处副本收敛 + composite 第四份同源收敛）；TUR9 import 以修复后实际使用为准；TUR10 收口——全量禁网 **4469 passed / 48 skipped / 1 xfailed / 0 failed**、红线 0 违规、前端三件套全绿；PR #100 描述勘误与 10 条 review 线程逐条回执（2026-12-21 经用户授权）。交付经 PR [#102](https://github.com/chanity256/Switchyard/pull/102)（stacked on #100）合入 fork/main（`3c9bdc0`）。
> - 遗留：见 [TOKEN_USAGE_FOLLOWUPS_SPEC.md](41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md)（原遗留台账 token-usage-stats-followups，FU1–FU8 本规格维持不动；2026-12-21 单文件晋升为 TUF 规格）；TUS7 类门控冒烟按 D4 由下次门控回归自然覆盖。

> **版本 v0.1（2026-12-21）**
>
> - **起源与决策依据**：PR [#100](https://github.com/chanity256/Switchyard/pull/100) 的 droid review（Factory Joy，2026-12-21）提出 10 条发现（3 P1 / 7 P2）；本地 worktree `feat/tus-token-usage` @ `8185c5c` 上经三路并行核实**全部属实、无一误报**（核实证据与逐条裁决见 §4）。用户会话拍板（2026-12-21）：D1 补 TUS6 前端实现、D2 全部 10 条入本规格。**跳过提案**（决策依据即本章与 §4，未走 backlog 草案）。
> - **基线**：分支 `feat/tus-token-usage` @ `8185c5c`（PR #100 被审查 head，droid review 锚定同一 commit）。
> - **契约依据**：[38_TOKEN_USAGE_STATS_SPEC_frozen.md](../frozen/38_TOKEN_USAGE_STATS_SPEC_frozen.md)（token_usage 归一契约、§3.2 计数口径、§3.5 前端交付物、D7/D8）；修复不得违反其 §2 非目标（不因统计改变重试、降级与失败语义）。
> - **任务前缀**：TUR（**T**oken **U**sage **R**eview），已核查与全部既有系列（TUS / ORF / OF / EV / …）不冲突。

## 1 背景

PR #100（TUS 系列收口）合入前经 droid review 产出 10 条发现。本地三路 subagent 只读核实结论：

1. **全部属实**。包括最严重的一条：TUS6 前端交付（`TokenUsageSection`、`normalizeTokenSummary`、两个 Trace 详情页接入、fake API seed、vitest / Playwright 用例）在仓库**任何分支都不存在**（`git log --all --grep=TUS6` 零命中），而 38 号冻结规格任务表与冻结记录声称「已完成」并引用了具体测试数字（vitest 299 passed / Playwright 31 passed）——冻结记录含不实交付声明。
2. 3 条违反 38 号规格 §3.2 计数契约的口径错误（失败调用计数 / 用量丢失）。
3. 其余为文档勘误与代码卫生项。

本规格承接全部修复工作；38 号为已冻结规格不新增任务（流转纪律），勘误方式见 D3。

## 2 决策记录

| 编号 | 决策 | 结论 |
|------|------|------|
| D1 | TUS6 前端未交付但冻结记录声称已交付，如何处理 | **补 TUS6 前端实现**（用户 2026-12-21 拍板）：按 38 号 §3.5 交付物补齐，同步按 D3 勘误冻结记录中的不实声明 |
| D2 | 收录范围 | **全部 10 条**（用户 2026-12-21 拍板）：3 P1 + 3 正确性 P2 + 4 文档/清理 P2 全部入任务表，按严重度排期 |
| D3 | 38 号冻结规格的勘误方式 | 冻结规格**任务表历史行不改写**；以「冻结记录头追加一行勘误」说明——TUS6 实际交付于本规格（TUR0），38 号任务表 TUS6 行「已完成」及所引测试数字为冻结时误记，以 TUR0 实测为准；§6 验收清单勾选在 TUR 收口时按实测补齐（TUR7）。最小回写、不重写历史 |
| D4 | 门控真实冒烟是否重跑 | TUR1/TUR3/TUR5 仅改变**统计口径**不改变请求行为，TUR4 是测试自身缺陷修正；不强制花 token 重跑 TUS7 门控冒烟，由下次门控回归自然覆盖；38 号 §3.2 口径用离线单测锁死 |

## 3 目标与范围

### 3.1 In Scope

| 模块 | 交付物 | 优先级 | 一句话目标 |
|------|--------|--------|-----------|
| `frontend/` | TUS6 补齐（TUR0） | P1 | token_summary 前端消费链路按 38 号 §3.5 兑现 |
| `src/core/query_engine/reranker.py` + `src/libs/reranker/llm_reranker.py` | 口径修正（TUR1） | P1 | 失败的 LLM rerank 调用不计入 `calls`，对齐 §3.2 |
| `src/observability/evaluation/eval_runner.py` + `composite_evaluator.py` | judge 用量聚合（TUR2） | P1 | composite+ragas 组合下 judge 桶不再静默丢失（D8 承诺） |
| `src/libs/mode_router/system_one_router.py` | usage 与解析解耦（TUR3） | P2 | 解析失败但已收到响应时 mode_routing 仍记账 |
| `tests/e2e/test_token_usage_integration.py` | 测试缺陷修正（TUR4） | P2 | 重试分支触发时断言不再必然失败 |
| `src/observability/evaluation/ragas_adapters.py` | 计数顺序修正（TUR5） | P2 | 失败的 embed_one 调用不计入 `calls` |
| `docs/backlog/token-usage-stats-followups_backlog.md` | 编号勘误（TUR6） | P2 | 头部「36 号」改「38 号」 |
| `docs/frozen/38_TOKEN_USAGE_STATS_SPEC_frozen.md` | 冻结记录勘误 + checklist（TUR7） | P2 | 按 D3 最小回写 |
| `src/core/trace/token_usage.py` + 两处消费方 | 单一事实源（TUR8） | P2 | token 键元组与取值函数收敛导出复用 |
| `src/libs/mode_router/base_mode_router.py` | import 清理（TUR9） | P2 | 删除未用 `normalize_usage` import |
| 收口动作 | 回归 + PR 描述修正（TUR10） | P1 | 全量禁网回归、前端三件套、PR 描述与事实一致 |

### 3.2 Out of Scope（明确不做）

- 不改任何请求行为、重试、降级与失败语义（38 号 §2 非目标）；本规格全部 `src/` 改动只涉及统计口径与实例状态读取。
- 不做 token-usage-stats-followups 台账（已晋升为 [TOKEN_USAGE_FOLLOWUPS_SPEC.md](41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md)）FU1–FU8（含 FU7 并发串线观察点——TUR3 修复不改变 `last_usage` 实例状态模式）。
- 历史 trace JSONL 不回填；不新增 provider usage 字段形态；零新依赖。
- 不重写 38 号任务表历史行；不迁移既有测试的既有断言语义（TUR4 是唯一测试改动，属缺陷修正并留演示说明）。

## 4 修复设计（发现 → 证据 → 修复方向）

每条含 droid review 的 GitHub discussion 线程号便于追溯；「核实」列为本地 subagent 核实结论的证据锚点。

### TUR0（P1）TUS6 前端补齐 — review `f-tus6-frontend-missing`（thread r4998357053）

- **核实证据**：`git diff fork/main...HEAD -- frontend tests/e2e_web` 为空；`frontend/` 下 `token_summary|TokenUsageSection|normalizeTokenSummary` 零匹配；`git log --all --grep=TUS6` 零命中。38 号 §3.5（L247–250）、任务表 TUS6 行（L294，引 vitest 299 / Playwright 31）、冻结记录完成概要均声称已交付。
- **修复方向**：按 38 号 §3.5 交付物补齐——`frontend/lib` 类型与 `normalizeTokenSummary` 归一 helper；`TokenUsageSection.tsx` 汇总组件（按 llm / embedding / sidecar_llm 三类，D7 口径对齐 `TraceService.stage_tokens()` 映射）；两个 Trace 详情页接入（服务端已返回 `TraceDetail.token_summary`，200 条截断前计算的字段直接消费）；fake API server trace 种子补 `token_summary` 数据；vitest 组件用例 + Playwright 页面断言。
- **验收**：前端三件套（typecheck / lint / vitest）全绿；Playwright e2e 含 token 汇总区块渲染断言全绿；两个详情页实渲染核对类别汇总数字与 trace JSONL 阶段 details 一致。

### TUR1（P1）rerank 内部 fallback 不计失败调用 — `f-reranker-internal-fallback-counts-failed-call`（thread r4998357063）

- **核实证据**：`llm_reranker.py:177-180` `except Exception` 分支置 `last_fallback=True` 后正常返回截断列表（`last_token_usage=None`）；`reranker.py:116-119` 识别 internal fallback 后仍走 L146 `_backend_token_usage()`，其 L190-202 无条件 `accumulator.add(None)` → `{"calls": 1, "calls_with_usage": 0}`。违反 38 号 §3.2（L202）「失败调用不计入 calls」，且与直接抛异常的 `_fallback` 路径（L113，不读 usage）不一致。现有测试只覆盖后端直接抛异常路径（`test_llm_reranker.py:420` 只断言 LLMReranker 自身状态）。
- **修复方向**：`Reranker.rerank` internal fallback 分支不调用 `_backend_token_usage()`（不写 `rerank.details.token_usage`）；补单测锁定区分——LLM 异常 → internal fallback → 阶段无 token_usage；LLM 正常返回但 parse 失败 → calls 照常计数（已收到响应）。

### TUR2（P1）CompositeEvaluator 聚合 judge 用量 — `f-composite-judge-usage-lost`（thread r4998357078）

- **核实证据**：`evaluation_service.py:113` 默认 `backend="composite"`；`assembly.py:122-140` ragas.enabled 时把 RagasEvaluator 包进 CompositeEvaluator；`composite_evaluator.py` 无 `last_judge_usage`；`ragas_evaluator.py:174-176` 有该 property 且 L269-277 每次 evaluate 覆写；`eval_runner.py:323` 只读顶层 evaluator → judge 桶对 `QueryEvalResult.token_usage` / `EvalReport.token_usage` 静默丢失（trace details 内 ragas 适配器自己的记录仍在，丢的是汇总层）。默认配置下 ragas 成员被 D1-a 跳过不触发，启用即丢——这是 38 号 D8「RAGAS Judge → EvalReport」承诺路径。
- **修复方向**：`CompositeEvaluator` 聚合含 `last_judge_usage` 属性成员的用量（evaluate 后对成员求和合并并暴露同名 property，对齐既有 `last_token_usage` 实例状态先例；并发串线属 FU7 既有观察点，本任务不扩大处理）；补 composite+ragas 组合单测断言 `EvalReport.token_usage.judge` 非空。

### TUR3（P2）mode router 解析失败保留 usage — `f-mode-router-usage-lost-on-invalid-answers`（thread r4998357084）

- **核实证据**：`system_one_router.py:83-101` `parse_system_one_response` 校验 answers 失败时直接 raise（usage 已取出但未返回）；`:178-183` `last_usage = normalize_usage(usage)` 在 parse 返回后才执行；`base_mode_router.py:75-76` `decide` 进入 `_answers` 前重置 `last_usage=None`。补强证据：`engine.py:471-481` 的 `_route` except 分支**本来就**读 `router.last_usage` 记账——丢失完全发生在 router 内部。38 号 §3.2（L202）：「拿到响应但解析失败的调用照常计入，因为 token 已经花掉」。
- **修复方向**：usage 提取与答案校验解耦——`parse_system_one_response` 校验失败时把 usage 挂到 `ModeRouterError`（如 `exc.usage`），`_answers` 在 except 中也执行 `self.last_usage = normalize_usage(exc.usage)`；补单测：合法 JSON + usage 块 + answers 结构非法 → `mode_routing.token_usage` 仍记账。

### TUR4（P2）TUS7 重试路径断言修正 — `f-tus7-retry-trace-count-assertion`（thread r4998357099）

- **核实证据**：`pipeline.py:449-452` `run` 的 except 分支 `_record_failure` + `persist_trace` 后再 raise；`test_token_usage_integration.py:452-461` 对整个 `pipeline.run` 最多重试 2 次（捕获任意 Exception），第 2 次成功后同一 `traces_ingest.jsonl` 有 failed + success 两条 trace，`:463` `assert len(traces) == 1` 在重试分支被触发时必然失败。该测试由 `RAG_TOKEN_USAGE_INTEGRATION=1` 门控（另有隔离 workspace 与 `OPENCODE_API_KEY` 前置），默认 skip、不影响回归。
- **修复方向**：断言改按 `trace_id` / `status == "success"` 过滤出成功 trace 再做阶段断言（`len(traces) >= 1`）；文件内注释记录「失败 attempt 也会持久化 trace」这一管道既有语义。

### TUR5（P2）ragas fallback 计数顺序修正 — `f-ragas-embed-query-fallback-counts-before-call`（thread r4998357147）

- **核实证据**：`ragas_adapters.py:203-208` embed_query 鸭子类型回退路径先 `add(None)`（:205）再 `embed_one(text)`（:206）；对照 `embed_documents`（:190-195）与 embed_with_usage 路径（:197-202）均为调用返回后才 add。`add(None)` 语义（`token_usage.py:116-121`）为 calls+=1。违反 §3.2「失败调用不计入 calls」。影响面：仅无 `embed_with_usage` 的替身路径且替身抛错时。
- **修复方向**：`add(None)` 移到 `embed_one(text)` 成功返回之后；补替身抛错不计 calls 的单测。

### TUR6（P2）台账头部编号勘误 — `f-followups-header-spec-number`（thread r4998357107）

- **核实证据**：`token-usage-stats-followups_backlog.md:1` 注释写「起源：36 号」，正文 L5 起源链接与 MOC / backlog README / 冻结规格均为 38；36 号实为 `36_OCR_REVIEW_FOLLOWUPS_SPEC_frozen.md`（ORF）。
- **修复方向**：L1 注释「36 号」改「38 号」。一行勘误。

### TUR7（P2）38 号冻结记录勘误 + §6 checklist 勾选 — `f-frozen-spec-checklist-unchecked`（thread r4998357117）

- **核实证据**：38 号 §6 九条验收项全部 `- [ ]`，而 §5 任务表 TUS0–TUS8 标全部完成、冻结记录引实测数据；姊妹规格 34 号（L229-235）/ 36 号（L254-262）冻结时验收项全勾并附证据。
- **修复方向**（按 D3）：冻结记录头追加一行勘误（TUS6 实际交付于本规格、所引测试数字为冻结时误记，以 TUR0 实测为准）；§6 验收清单在 TUR 收口时按实测逐项勾选并附证据（对齐 34/36 号风格）。任务表历史行不改写。

### TUR8（P2）token helper 单一事实源 — `f-trace-service-duplicate-token-helpers`（thread r4998357125）

- **核实证据**：`trace_service.py:44` `_TOKEN_KEYS` 与 `:48-52` `_token_int` 同 `token_usage.py:38-45` 逐字相同（docstring 亦一致）；`ragas_evaluator.py:52` 第三份 `_TOKEN_USAGE_KEYS`；`trace_service.py:16` 已 `from core.trace.token_usage import normalize_usage`。层级核查：`token_usage.py` 为零依赖纯工具模块，跨包 import 无障碍，「服务层禁 import 核心组件」约束不适用。
- **修复方向**：`token_usage.py` 导出共享符号（公开名 `TOKEN_KEYS` / `token_int` 或维持私有名加入 `__all__`，取与模块现有导出风格一致者）；trace_service 与 ragas_evaluator 删除本地副本改 import；小单测断言三处引用同一对象防漂移。

### TUR9（P2）base_mode_router 未用 import 清理 — `f-base-mode-router-unused-import`（thread r4998357136）

- **核实证据**：`base_mode_router.py:15` import `normalize_usage`，全文件仅 L15 命中；`__all__`（L18）不含；无任何外部 re-export 用法（`__init__.py` / system_one_router / factory / engine 均只 import `BaseModeRouter` / `ModeRouterError`）。
- **修复方向**：L15 只留 `TokenUsage`。零行为影响，随手项。

### TUR10（P1）收口：回归与 PR 修正

- 全量禁网回归 `pytest tests -q` 全绿（注意主工作树跑全量前先还原未提交的 settings.yaml 改动）；`python scripts/check_redlines.py` 0 违规；前端 `(cd frontend && npm run typecheck && npm run lint && npm test)` + `npm run build` 后 `npm run e2e` 全绿。
- PR #100 描述修正：TUS6 交付状态改为「由 TUR 规格（本 PR 同批 commit 或后续 PR）补齐」，移除与事实不符的表述；droid review 线程逐条回执处置结论。

## 5 测试方案

- **离线确定性（零网络零模型）**：TUR1/TUR3/TUR5 各补口径单测（fake 后端注入，断言 `token_usage` 键的存在性与 calls 数）；TUR2 补 composite+ragas 聚合单测；TUR8 补同源断言单测。既有 fake 注入先例：`httpx.MockTransport` / fake LLM / fake embedding（38 号 §5 同源）。
- **既有测试语义（不得破坏）**：rerank 降级返回截断列表的既有行为不变（只改是否记 usage）；mode router fallback 决策与 `engine._route` except 记账路径不变；评估失败容错语义（EV3）不变；`stage_tokens` 汇总口径键集不变。
- **前端**：vitest 组件用例（TokenUsageSection 归一与分类渲染）+ Playwright 页面断言（离线假后端 + fake seed，需先 `npm run build`）。
- **门控**：TUR4 修正后不强制重跑真实冒烟（D4）；TUS7 类门控冒烟下次执行自然覆盖。
- **验收门**：全量禁网 `pytest tests -q` 全绿 + 红线 0 违规 + 前端三件套全绿。

## 6 任务排期与进度跟踪

按依赖排序：TUR0 独立（前端线）；TUR1/TUR2/TUR3 后端口径线可并行；TUR6/TUR7 文档线在收口前完成；TUR10 最后。

| 编号 | 任务 | 验收标准 | 对应发现（review 线程） | 状态 |
|------|------|----------|------------------------|------|
| TUR0 | TUS6 前端补齐：`normalizeTokenSummary` + `TokenUsageSection` + 两详情页接入 + fake seed + 前端测试 | §4/TUR0 验收；前端三件套与 Playwright 全绿 | f-tus6-frontend-missing（r4998357053） | **已完成**（2026-12-21：typecheck / lint 0 error、vitest 297 passed、build 成功、Playwright 33 passed 含 4 新增用例；两详情页汇总数字与 seed JSONL 经真实 `stage_tokens()` 核对一致） |
| TUR1 | rerank internal fallback 不计失败调用 + 单测 | §4/TUR1 验收；全量回归绿 | f-reranker-internal-fallback-counts-failed-call（r4998357063） | **已完成**（2026-12-21：`last_llm_responded` 区分两路径；范围内 53 passed，异常路径无 token_usage / 解析失败照常计数均有单测锁定） |
| TUR2 | CompositeEvaluator 聚合子级 judge 用量 + 单测 | §4/TUR2 验收；composite+ragas 用例断言 judge 桶非空 | f-composite-judge-usage-lost（r4998357078） | **已完成**（2026-12-21：`last_judge_usage` 聚合 property；范围内 101 passed，judge 桶非空端到端用例锁定） |
| TUR3 | mode router 解析失败保留 usage + 单测 | §4/TUR3 验收；answers 非法 + usage 合法仍记账 | f-mode-router-usage-lost-on-invalid-answers（r4998357084） | **已完成**（2026-12-21：`ModeRouterError.usage` 携带 + `_answers` except 记账；范围内 65 passed，engine 侧零改动自动生效） |
| TUR4 | TUS7 重试断言修正（按成功 trace 过滤） | §4/TUR4 验收；重试分支触发时断言通过 | f-tus7-retry-trace-count-assertion（r4998357099） | **已完成**（2026-12-21：按成功 attempt `trace_id` 过滤成功 trace 再断言；collect 4 例无错；未真实重跑门控（D4），由下次门控回归自然覆盖） |
| TUR5 | ragas fallback `add(None)` 移到成功后 + 单测 | §4/TUR5 验收；替身抛错不计 calls | f-ragas-embed-query-fallback-counts-before-call（r4998357147） | **已完成**（2026-12-21：`add(None)` 移到 `embed_one` 成功返回后；范围内 72 passed，替身抛错零计数 + 成功计 calls 两用例锁定） |
| TUR6 | 台账头部编号 36→38 勘误 | L1 与正文/全仓引用一致 | f-followups-header-spec-number（r4998357107） | **已完成**（2026-12-21，parent 直接执行） |
| TUR7 | 38 号冻结记录勘误行 + §6 checklist 按 TUR 收口实测勾选 | §4/TUR7 验收；对齐 34/36 号风格 | f-frozen-spec-checklist-unchecked（r4998357117） | **已完成**（2026-12-21：勘误行落冻结记录头；§6 九项按实测逐项勾选附证据，任务表历史行未改写） |
| TUR8 | `token_usage.py` 导出共享符号，两处副本收敛 | §4/TUR8 验收；同源单测绿 | f-trace-service-duplicate-token-helpers（r4998357125） | **已完成**（2026-12-21：公开名 `TOKEN_KEYS` / `token_int` 入 `__all__`，trace_service / ragas_evaluator 改 import；范围内 106 passed 含 3 例同源断言；集成时顺手收敛 composite_evaluator 第四份 `_JUDGE_TOKEN_KEYS`） |
| TUR9 | base_mode_router 未用 import 清理 | 仅 `TokenUsage`；全量回归绿 | f-base-mode-router-unused-import（r4998357136） | **已完成**（2026-12-21：与 TUR3 同 worker 执行；修复后 `normalize_usage` 在 except 分支实际使用故保留，ruff F401 零告警，取舍理由见报告） |
| TUR10 | 收口：全量禁网回归 + 红线 + 前端全套 + PR #100 描述修正与线程回执 | §5 验收门全绿；PR 描述与事实一致 | —（PR 级动作） | **已完成**（2026-12-21：全量禁网 4469 passed / 48 skipped / 1 xfailed / 0 failed、红线 0 违规、前端三件套全绿 + TUR0 的 build / Playwright 33 passed 证据；PR #100 描述勘误与 10 线程回执经用户授权执行，代码交付 stacked PR [#102](https://github.com/chanity256/Switchyard/pull/102)） |

## 7 验收清单

- [x] TUR0：两个 Trace 详情页渲染 token 汇总区块，数字与 trace JSONL 阶段 details 一致（Playwright 断言）。（2026-12-21 实测：Playwright 33 passed，逐行/小计与真实 `stage_tokens()` 核对一致；无 token 数据 seed 区块不渲染）
- [x] TUR1/TUR5：失败调用不计 `calls`、已收到响应的解析失败照常计入——38 号 §3.2 两种口径均有单测锁定。（TUR1 三口径用例 + TUR5 替身抛错零计数/成功计 calls）
- [x] TUR2：composite+ragas 组合下 `EvalReport.token_usage.judge` 非空。（端到端 fake 用例锁定）
- [x] TUR3：mode router 解析失败仍记 `mode_routing.token_usage`。（router 级 `last_usage` 保留断言 + `engine._route` 既有记账路径零改动）
- [x] TUR4：门控冒烟测试重试分支触发时断言通过。（按成功 attempt `trace_id` 过滤；未真实重跑，D4）
- [x] TUR6/TUR7：编号引用全仓一致（36→38）；38 号冻结记录勘误行落地；§6 按实测勾选。
- [x] TUR8：token 键元组与取值函数单一来源，三处同源单测绿。（公开名 `TOKEN_KEYS` / `token_int`；`is` 同源断言 3 例；composite 第四份一并收敛）
- [x] TUR9：无未用 import。（修复后 `normalize_usage` 实际使用故保留，ruff F401 零告警）
- [x] 全量禁网 `pytest tests -q` 全绿、`check_redlines.py` 0 违规、前端三件套 + e2e 全绿。（2026-12-21：4469 passed / 48 skipped / 1 xfailed / 0 failed；红线 0 违规；typecheck / lint 0 error、vitest 297 passed、build 成功、Playwright 33 passed）
- [x] PR #100 描述修正并逐线程回执处置结论。（2026-12-21 经用户授权执行：描述 TUS6 段与验证段勘误、标题补注；10 条线程逐条回执处置结论；交付经 stacked PR [#102](https://github.com/chanity256/Switchyard/pull/102)，base=feat/tus-token-usage）

## 8 回写清单（收口时执行）

- [x] [MOC.md](../MOC.md)：本规格冻结时分区索引与谱系表状态回填（立项行已建；2026-12-21 本地收口状态已回填）。
- [x] [38_TOKEN_USAGE_STATS_SPEC_frozen.md](../frozen/38_TOKEN_USAGE_STATS_SPEC_frozen.md)：TUR7 勘误行与 §6 勾选（唯一允许的冻结规格回写，按 D3 最小化；任务表历史行未改写）。
- [x] token-usage-stats-followups_backlog.md（已晋升为 [TOKEN_USAGE_FOLLOWUPS_SPEC.md](41_TOKEN_USAGE_FOLLOWUPS_SPEC_frozen.md)）：TUR6 编号勘误。
- [x] PR #100 描述与 review 线程回执。（2026-12-21 经授权执行；交付 stacked PR [#102](https://github.com/chanity256/Switchyard/pull/102)）
- [ ] AGENTS.md：**不更新**（本规格冻结并构成某模块「编码前必读」契约时才按纪律新增条目；预计改 trace token 写入点者先读本规格的场景并入 38 号既有条目即可，届时在 38 号条目补注「review 修复见 TUR 规格」）。

隐私注记：不适用——无新公开路由、无新增外发第三方边界（仅统计口径与 UI 汇总）。
