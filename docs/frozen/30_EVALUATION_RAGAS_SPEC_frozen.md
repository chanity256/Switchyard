<!-- 规格定位：RAGAS 评估链路答案生成与 Judge 装配（EVALUATION_RAGAS）的开发规格。基线状态：主规格 H1–H3（RagasEvaluator / CompositeEvaluator / EvalRunner）、WC4.2 / WP2（Web UI Evaluation 路由与前端）、GS0–GS5（29 号冻结规格，修正版 golden set）均已完成。本规格在既有评估链路上增量补齐答案生成、Judge LLM/Embedding 桥接适配与真实施测契约，不替换既有检索评估链路，不破坏 custom 三项工程指标语义。 -->

# RAGAS 评估链路答案生成与 Judge 装配规格（EVALUATION_RAGAS）

> **📌 冻结记录**
>
> - 冻结时间：2026-12-10
> - 完成概要：EV0–EV7 共 8 项任务全部收口——EV0 依赖/API 探针 + D1–D5 终裁；EV1 `[eval]` 可选依赖组与 `ragas_adapters.py` Judge 桥接（10/10）；EV2 `RagasEvaluator` 真实契约（SingleTurnSample 数据集 / D4 指标选择 / NaN 过滤，26/26）；EV3 `AnswerGenerator.generate()` 与 `EvalRunner` 答案链路（43/43）；EV4 `evaluation.ragas` 配置开关 + `assembly.py` Web UI/CLI 装配单一来源（16/16）；EV5 题集 5 条 `expected_answer`（D5 纪律）；EV6 全量禁网 3852 passed + 前端三件套 + 安装 `[eval]` 后切分 drift guard 零漂移 + USAGE_GUIDE/README/MOC 回写；EV7 门控真实冒烟（经用户批准）：门控集成测试 2/2、CLI 与 Web UI 同源 API 实跑均 `evaluated=5 / failed=0`，指标全部有限且在 [0,1]（实测分数见 §5 EV7 行）。验收清单 10/10。
> - 遗留：无派生台账——ragas v1.0 legacy 指标迁移（`ragas.metrics.collections`）备忘见 §5 进度备注；用户 8600 端口旧代码 Web UI 实例需重启后方为修复后行为（§5 EV7 行）。

> 版本：0.1 — 立项版（2026-12-09）；任务前缀 EV。由原 backlog 草案审查修订后单文件晋升为可执行规格（10 项原提案漏洞/自相矛盾勘误见 §1.3）
>
> 起源与决策依据：由 `docs/backlog/evaluation-ragas-answer-generation_backlog.md` 单文件晋升（草案为 2026-12-09 会话调研产物，未曾入库，原文不在 git 历史；三问与 10 项审查勘误均并入第 1 章）。契约依据：[01_DEV_SPEC_frozen.md](01_DEV_SPEC_frozen.md)（H1–H3 评估器与运行器契约）、[08_WEBUI_PARITY_SPEC_frozen.md](08_WEBUI_PARITY_SPEC_frozen.md)（WP1/WP2 Evaluation 页与 `POST /evaluations` 契约）、[20_CROSS_ENCODER_RERANKER_SPEC_frozen.md](20_CROSS_ENCODER_RERANKER_SPEC_frozen.md)（可选依赖组与惰性装配先例）、[29_GOLDEN_SET_REFRESH_SPEC_frozen.md](29_GOLDEN_SET_REFRESH_SPEC_frozen.md)（D1/D5 golden set 维护纪律）、[sirchmunk-hybrid-benchmark_backlog_frozen.md](sirchmunk-hybrid-benchmark_backlog_frozen.md)（§53 在案记录）
>
> 基线：`main`（29 号规格 GS0–GS5 已合入）；当前 `.venv` 未安装 `ragas` / `datasets` / `langchain-openai`（仅有 `langchain-core 1.5.4`）；`config/settings.yaml` 的 `evaluation.backends` 默认 `[ragas, custom]`；前置决策 D1–D5 已于 2026-12-10 经 EV0 探针实证 + 用户裁决落盘（见 §1.4），EV1 起可动工
>
> 日期：2026-12-09

## 目录

- 1 项目概述与决策依据（含 §1.3 原提案审查勘误、§1.4 三问与前置决策 D1–D5）
- 2 核心目标与范围（In Scope / Out of Scope）
- 3 技术选型与模块设计（架构图、选型对比、逐模块契约）
- 4 测试方案（离线确定性测试、门控冒烟、既有测试语义清单）
- 5 任务排期与进度跟踪（EV0–EV7）
- 6 验收清单
- 7 实现合入后的回写清单
- 8 隐私注记

---

## 1. 项目概述与决策依据

### 1.1 结论速览

| 问题 | 结论 |
|------|------|
| 要解决什么问题？ | Web UI Evaluation 页（及 `scripts/evaluate.py --evaluator ragas`）选择 `ragas` 后端时，任务虽以 `succeeded` 结束，但每条用例均报 `ValueError: ragas metrics require a non-empty 'answer' kwarg`，`evaluated=0`、零指标产出；且 `RagasEvaluator` 自身存在数据集形态、参考答案类型、`NaN` 泄漏与 Judge LLM/Embedding 未装配四层问题，即使补齐 `answer` 也无法在真实 `ragas` 上跑通 |
| 定位是什么？ | 既有评估链路的增量补齐：在 `EvalRunner` 补答案生成、在 `RagasEvaluator` 与新增轻量桥接适配器 `ragas_adapters.py` 修正真实 `ragas` 适配并复用项目 `BaseLLM` / `BaseEmbedding`、在 Web UI 与 CLI 双入口统一装配；不替换既有检索评估链路，不改 `custom` 三项工程指标语义 |
| 实施范围（已决策） | EV0（前置依赖/API 实测 + D1–D5 终裁）与 EV1–EV6 为承诺任务；EV7 门控真实冒烟（`RAG_LLM_INTEGRATION=1`）在 EV6 全绿且安装可选依赖组 `[eval]` 后执行 |
| 主要代价 | 启用 `ragas` 时每条用例增加 1 次答案生成 LLM 调用 + RAGAS 内部多次 Judge LLM / Embedding 调用（延迟从百毫秒级升至数十秒级，产生外部模型 token 费用）；`pyproject.toml` 新增可选依赖组 `[eval]`（不进主依赖、不进 CI 禁网环境） |

### 1.2 现状与根因实证

2026-12-09 用户在 Web UI Evaluation 页选择 `ragas` 后端（其余默认）运行评估后，界面显示任务状态绿标 `succeeded`，结果区 `0 evaluated / 5 failed`，每条用例 `Retrieved top-1` 为空且 `Error` 列均报：

```text
ragas metrics require a non-empty 'answer' kwarg (the generated answer being evaluated)
```

源码全链路核查确认存在 **7 个环环相扣的缺口**（而非单点漏传参数）：

| 环节 | 代码位置 | 实证事实 |
|------|----------|----------|
| ① EvalRunner 只做检索，不生成答案也不传原文上下文 | [eval_runner.py](../../src/observability/evaluation/eval_runner.py) `EvalRunner.run` | 仅调用 `self._evaluator.evaluate(case.query, retrieved_ids, case.expected_chunk_ids, top_k=top_k)`，从不传 `answer` 与 `contexts`（尽管 `RetrievalResult.text` 已在内存中） |
| ② 单条异常隔离导致任务标 `succeeded` 且抹空 `retrieved_ids` | [eval_runner.py](../../src/observability/evaluation/eval_runner.py) `EvalRunner.run` `except Exception` + [evaluations.py](../../src/api/routes/evaluations.py) | 单条评估失败被捕获写入 `QueryEvalResult.error` 后继续执行，最终返回 `EvalReport(evaluated=0, failed=5)` 而不抛异常，`TaskManager` 将整批任务标为 `succeeded`；且异常分支硬编码 `retrieved_ids=[]`，把已检索成功的 chunk id 一并抹空 |
| ③ RagasEvaluator 与真实 `ragas` 运行契约不兼容 | [ragas_evaluator.py](../../src/observability/evaluation/ragas_evaluator.py) | (a) 传裸 Python `dict` 给 `ragas.evaluate()`，而非 `EvaluationDataset` / `datasets.Dataset`；(b) `"ground_truth": [list(golden_ids)]` 把 chunk id 列表当参考答案，类型与语义均错位；(c) 未过滤 `NaN`/`Inf`（`float('nan')` 不抛 `ValueError`，会污染聚合均值与 JSON 序列化）；(d) `ragas` 未装入 `.venv` 且无 `[eval]` 可选依赖组 |
| ④ Judge LLM 与 Embeddings 均未装配 | [evaluator_factory.py](../../src/libs/evaluator/evaluator_factory.py) `_ragas_ctor` + [evaluation_service.py](../../src/observability/dashboard/services/evaluation_service.py) | `EvaluatorFactory.create("ragas")` 无参构造，`llm=None`、`embeddings=None`；真实 `ragas` 会退回内置 OpenAI 默认 client（强依赖 `OPENAI_API_KEY`），完全绕开项目配置的 `settings.llm`（DeepSeek）与 `settings.embedding`（OpenCode Go，带 `dimensions: 2048` 与防 Cloudflare 1010 的自定义 `extra_headers`） |
| ⑤ `composite` 默认后端与 `evaluation.backends: [ragas, custom]` 冲突 | [settings.yaml](../../config/settings.yaml) + [evaluation_service.py](../../src/observability/dashboard/services/evaluation_service.py) | Web UI 与 CLI 的默认后端均为 `composite`，仓库配置默认 `backends: [ragas, custom]`：若 `composite` 不生成答案则 `ragas` 恒失败；若无条件生成答案则在用户跑默认评估（或 `ragas` 未安装）时隐性消耗 LLM token |
| ⑥ CLI 入口绕过服务层且渲染写死 `hit_rate` | [scripts/evaluate.py](../../scripts/evaluate.py) `build_runner` / `render_report` | `build_runner` 直接构造 `EvaluatorFactory.create("ragas")` 与 `EvalRunner`，不经过 `EvaluationService`；`render_report` 按 `hit_rate == 1.0` 判状态，纯 `ragas` 报告无 `hit_rate` 会把全部成功用例误显为 `✗ miss` |
| ⑦ Golden Set 缺少参考答案字段 | [eval_runner.py](../../src/observability/evaluation/eval_runner.py) `GoldenTestCase` + [golden_test_set_eval_collection_20261209.json](../../tests/fixtures/golden_test_set_eval_collection_20261209.json) | 现有题集仅有 `query / expected_chunk_ids / expected_sources`，缺少基于原文的 `expected_answer`（`context_precision` 等有参考指标需要参考答案文本） |

### 1.3 原提案审查与勘误记录

对原草案 `evaluation-ragas-answer-generation_backlog.md` 逐项源码核查，发现以下 **10 处漏洞、自相矛盾或违反治理纪律之处**，已在本规格全部修正：

| # | 原提案表述 | 核查发现的漏洞 / 矛盾 | 本规格修正 |
|---|-----------|----------------------|-----------|
| 1 | §2.1 EV5 要求「`RagasEvaluator` 的 `ground_truth` 改用答案文本」，下一行却写 `ragas_evaluator.py`「**不改**」 | **直接自相矛盾**；且漏掉裸 `dict` 入参、`NaN`/`Inf` 未过滤、无参考答案时 `context_precision` 语义、`ragas` v0.2+ `EvaluationResult` 提取 4 处运行必炸缺陷 | EV2 明确重构 `ragas_evaluator.py`（保留既有单测兼容与 `answer` 必填校验，修正数据集构建、参考答案、`NaN` 过滤与结果解析） |
| 2 | §2.1 EV2 仅对 `backend == "ragas"` 装配 LLM，称其余后端不构建 | 忽略 `config/settings.yaml` 默认 `evaluation.backends: [ragas, custom]` 且 UI/CLI 默认后端是 `composite`；也未处理「`ragas` 未安装时应先拦截、禁止先烧 LLM token 再报 `ImportError`」 | 设立前置决策 **D1** 统一 `ragas` / `composite` 触发语义；规定 `EvalRunner` / 服务层先过可用性预检（`ragas` 已安装 + 凭据有效）再调 LLM 生成答案 |
| 3 | §1.2 与 §2.1 文件清单完全遗漏 [scripts/evaluate.py](../../scripts/evaluate.py) | CLI `build_runner()` 绕过 `EvaluationService` 独立构造 `EvalRunner`，且 `render_report()` 写死 `hit_rate` 导致纯 `ragas` 误标 `✗ miss` | 纳入 EV4：抽取共享装配函数供 `EvaluationService` 与 `scripts/evaluate.py` 共用，并修正 `render_report()` 对非检索指标的展示 |
| 4 | §2.1 EV3 声称「零新增模块」且用 `LangchainLLMWrapper` 包装 `settings.llm` | ① 漏掉 `answer_relevancy` 强依赖的 **`embeddings`**；② `.venv` 未装 `langchain-openai`；③ 项目 `embedding` 用 OpenCode Go 端点，带 `dimensions: 2048` 与防 Cloudflare 1010 的 `extra_headers`，另建 LangChain client 会丢配置且不支持全部 4 个 provider | 推翻「零新增模块」假设：新增 `src/observability/evaluation/ragas_adapters.py` 轻量桥接 `BaseLLM` / `BaseEmbedding`（复用 `LLMFactory` / `EmbeddingFactory`，零新增 LangChain provider 依赖，天然继承 `extra_headers` / `dimensions` / 四 provider） |
| 5 | §1.1 / §1.2 ③ 将「显示 succeed」归因为「每条检索查询显示 succeed」 | 核对前端 [EvalReportView.tsx](../../frontend/components/evaluation/EvalReportView.tsx) 与 `eval_runner.py`：绿标 `succeeded` 是整个后台 `TaskModel.status`；且异常分支 `retrieved_ids=[]` 反而把已检索成功的结果抹空了 | §1.2 纠正归因；EV3 在评估阶段失败时保留已拿到的 `retrieved_ids`（检索阶段失败仍为空） |
| 6 | §2.1 EV1 称「复用 `AnswerGenerator` + 同步 `llm.chat()`」，未处理同步接口、空检索与答案落盘 | `AnswerGenerator` 仅有流式 `stream()` 无同步 `generate()`；未定义空检索（`results=[]`）送进 RAGAS 的行为；`QueryEvalResult` 无 `answer` 字段导致无法排查低分原因 | EV3 明确复用 `AnswerGenerator.select()` + `build_messages()` + `llm.chat()`（或增同步 `generate()`）、空检索短路口径、以及 `QueryEvalResult.answer` 只增可选字段 |
| 7 | 未识别既有单测构造签名约束 | [test_evaluation_service.py](../../tests/unit/test_evaluation_service.py) 的 `FakeEvalRunner.__init__(self, s, hybrid_search=None, evaluator=None)` 不收 `llm=` 参数；[test_eval_runner.py](../../tests/unit/test_eval_runner.py) 传 `settings=object()` | §4.2 逐条登记既有测试语义；`_default_runner_factory` 在不需要答案生成时不传新关键字参数，且 `EvalRunner` 对裸 `object()` settings 容错 |
| 8 | §2.2 EV6 要求「29 号规格选用表同步」 | **违反文档治理红线**：[29_GOLDEN_SET_REFRESH_SPEC_frozen.md](29_GOLDEN_SET_REFRESH_SPEC_frozen.md) 已冻结，只读不可修改 | EV6 改为更新常驻文档 [USAGE_GUIDE.md](../reference/USAGE_GUIDE.md) 与 `README.md`，绝不回改 29 号冻结规格 |
| 9 | §2.1 EV5 要求改 `tests/fixtures/golden_test_set.json`；§2.2 顺序把 EV4 与 EV5 写反 | 违反 29 号冻结规格 D1（不动原历史 fixture）与 D5（参考答案须据原文人工核对，不得抄 LLM 输出）；任务编号顺序笔误 | EV5 严守 29 号规格 D1/D5（不动原 `golden_test_set.json`），决策 D5 明确带参考答案题集形态；重排任务编号为 EV0–EV7 |
| 10 | §2.1 EV2 称「`settings.llm` 未配置提前报错」且缺失隐私注记 | `settings.llm` 在 `settings.py` 是必填节不会为 `None`，实际故障是 API Key `${...}` 占位符未解析 / provider 未注册 / `ragas` 未安装；且缺失外发第三方隐私边界说明 | §3.3 改为校验 `ragas` 可用性与凭据/工厂可构造性；补齐 §8 隐私注记 |

### 1.4 决策依据（三问）与前置决策（D1–D5）

**三问（由原提案并入并修订）**：

1. **解决了哪个已经观察到的问题？** Web UI Evaluation 页与 CLI 选择 `ragas` 后端时 100% 报错（`evaluated=0`，`ValueError: ragas metrics require a non-empty 'answer' kwarg`），使已暴露在 UI 下拉框与 `settings.yaml` 默认配置里的 RAGAS 评估能力完全不可用。本规格补齐答案生成、Judge 桥接与真实 `ragas` API 适配，使 RAGAS 成为真正可运行的生成质量评估后端。
2. **是否有更简单、改动更小的方案？** 更小方案是在 UI / CLI 隐藏或禁用 `ragas` 选项（文档口径收口），零运行时改动但等同于放弃生成质量评估（`faithfulness` / `answer_relevancy` / `context_precision`）。若保留生成质量评估能力，则答案生成 + 真实 `ragas` 数据集适配 + Judge LLM/Embedding 桥接三者缺一不可，本方案（复用既有 `AnswerGenerator`、`LLMFactory`、`EmbeddingFactory` 与前端动态指标渲染，不改 HTTP API 契约）已是最小完整闭环。
3. **如何通过测试、指标或用户流程确认它确实有效？** (a) 离线确定性单测：注入 fake LLM / fake Embedding / fake `ragas.evaluate` 验证全链路（`EvalRunner`、`RagasEvaluator`、`ragas_adapters`、`EvaluationService`、`scripts/evaluate.py`）零网络全绿，且既有 `custom` / `composite` 回归全绿；(b) 门控真实验证（`RAG_LLM_INTEGRATION=1`）：安装 `[eval]` 可选依赖组后，对修正版题集端到端实跑产出非 `NaN`、区间 `[0, 1]` 的 `faithfulness` / `answer_relevancy` / `context_precision` 数值，Web UI Evaluation 页与 CLI 均正常展示聚合与逐条指标。

**前置决策（已于 2026-12-10 经 EV0 探针实证 + 用户裁决落盘；EV1–EV7 据此执行）**：

| 编号 | 决策项 | 候选方案与推荐口径 | 状态 |
|------|--------|-------------------|------|
| D1 | `composite` 后端遇到 `ragas` 时的行为 | **采用（D1-a）**：新增配置 `evaluation.ragas.enabled`（默认 `false`）——**显式选 `backend="ragas"` 时始终启用答案生成与 RAGAS Judge**（若未装 `ragas` 或凭据未解析则清晰报错，不先烧生成 token）；**选 `backend="composite"` 时仅当 `evaluation.ragas.enabled=true` 才跑答案生成 + RAGAS**，否则保持现有离线零 token 行为（`CompositeEvaluator` 跳过或降级 ragas，不消耗 token）。备选（D1-b，否决）：只要 `composite` 包含 `ragas` 且已安装就自动调 LLM 生成（默认跑评估会隐性烧 token 且拖慢数十倍） | ✅ 已终裁（2026-12-10） |
| D2 | `ragas` 目标版本与依赖形态 | **采用**：在 [pyproject.toml](../../pyproject.toml) `[project.optional-dependencies]` 新增 `eval = ["ragas==0.4.4"]`（EV0 探针锁定：`datasets>=4.0` / `langchain` / `langchain-openai` 等由 ragas 自身传递依赖拉入，无需单列），**不进主依赖、不进 CI 禁网环境**，对齐 `rerank`（20 号规格）与 `ingest-formats`（04 号规格）先例；`RagasEvaluator` 保持延迟导入优雅降级。**探针实证**：主 `.venv` `pip install --dry-run` 解析零冲突；安装将带入约 40 个传递依赖并升级 `langchain-core 1.5.4→1.9.3`、`langchain-protocol 0.0.18→0.0.22`（主 venv 中 langchain-core 唯一消费方为 `langchain-text-splitters 1.1.2`，pip 解析器确认其兼容 1.9.3）；**安装 `[eval]` 后必须在 EV6 重跑摄取切分 drift guard / 全量禁网 pytest 验证零行为漂移** | ✅ 已终裁（2026-12-10） |
| D3 | Judge LLM / Embeddings 配置来源 | **采用（D3-a）**：默认复用 `settings.llm`（生成答案 + RAGAS Judge）与 `settings.embedding`（`answer_relevancy` 向量化），经 `LLMFactory` / `EmbeddingFactory` 构造并通过 `ragas_adapters.py` 桥接；不做独立第二套 Judge 模型配置（避免配置膨胀，后续有强需求再扩 `evaluation.judge_llm`） | ✅ 已终裁（2026-12-10） |
| D4 | 题集缺失 `expected_answer` 时有参考指标的行为 | **采用（D4-a）**：`expected_answer` 存在且非空时，启用默认三指标（`faithfulness`、`answer_relevancy`、`context_precision`）并传入 `reference=expected_answer`；`expected_answer` 缺失或为空时，**不把 `golden_ids` 充当参考答案**，改用无参考指标集（`faithfulness`、`answer_relevancy` + `ContextPrecisionWithoutReference`）。**EV0 探针实证**：`LLMContextPrecisionWithoutReference`（legacy，`name=llm_context_precision_without_reference`）与 `ragas.metrics.collections.ContextPrecisionWithoutReference` 均存在于 ragas 0.4.4，可用 | ✅ 已终裁（2026-12-10） |
| D5 | 带 `expected_answer` 的评估题集文件形态 | **采用（D5-a 增补形态）**：不动原 `tests/fixtures/golden_test_set.json`（严守 29 号规格 D1）；给 `golden_test_set_eval_collection_20261209.json` 增补可选 `expected_answer` 字段（逐条据对应 `expected_chunk_ids` 的 Chroma 原文人工核对编写，严守 29 号规格 D5，不改现有 `query`/`expected_chunk_ids`/`bound_index` metadata）；loader 侧向后兼容（字段缺省 `None`），未增补的题集仍可跑 `custom` 与无参考 RAGAS（D4） | ✅ 已终裁（2026-12-10） |

**EV0 探针实证记录（2026-12-10，隔离 venv `ragas 0.4.4` + 主 `.venv` dry-run）**：

- `ragas.evaluate()` 签名：`evaluate(dataset: Dataset | EvaluationDataset, metrics, llm: BaseRagasLLM | LangchainLLM, embeddings: BaseRagasEmbeddings | LangchainEmbeddings, ..., raise_exceptions: bool = False, run_config: RunConfig | None, ...) -> EvaluationResult`；结果类实际位于 **`ragas.dataset_schema.EvaluationResult`**（`ragas.evaluation.EvaluationResult` 同物，顶层 `ragas.EvaluationResult` **不可导入**），`.scores` 为 `list[dict[str, Any]]`，另有 `to_pandas() / total_tokens / total_cost`。
- 数据集形态：`EvaluationDataset([SingleTurnSample(user_input, response, retrieved_contexts, reference, ...)])`，`SingleTurnSample` 全字段可选；`retrieved_contexts` 即真原文 contexts，`response` 即生成答案，`reference` 即参考答案。
- Judge 接口（EV1 适配器据此实现）：`BaseRagasLLM`（dataclass）抽象方法 `generate_text(prompt: PromptValue, n, temperature, stop, callbacks) -> LLMResult` / `agenerate_text` / `is_finished(response) -> bool`，`LLMResult` 位于 `langchain_core.language_models.llms`（core 1.9.3）；`BaseRagasEmbeddings` 抽象方法为 langchain 风格 `embed_documents(texts) / embed_query(text) / aembed_documents / aembed_query`（**非** `embed_texts`/`embed_one`，§3.3/§4.1 已据此修正）；`LangchainLLMWrapper` / `LangchainEmbeddingsWrapper` 在 0.4.4 已是弃用 stub（init 只收弃用提示参数），不可作桥接方案。
- 指标可用性：`ragas.metrics.faithfulness / answer_relevancy / context_precision` 在 0.4.4 可用但已标弃用（v1.0 移除，迁移目标 `ragas.metrics.collections`，后者要求另一套 `InstructorBaseRagasLLM` 接口）——**首期沿用 legacy 指标路径**（与 `BaseRagasLLM` 接口匹配），v1.0 迁移记入遗留。
- **NaN 泄漏实证**：离线 fake-judge 冒烟（judge 返回不可解析文本 + `raise_exceptions=False`）→ `res.scores == [{'faithfulness': nan, 'answer_relevancy': nan, 'context_precision': nan}]`，NaN 直接落入结果且指标异常被吞为解析失败——§1.2 ③(c) 成立，`math.isfinite` 过滤 + 全空抛 `RuntimeError` 的契约必要。
- 依赖链探针：`pip install --dry-run "ragas>=0.2,<1.0"` 在主 `.venv` 解析零冲突（`Would install` ragas-0.4.4 + datasets-5.2.0 + langchain-1.5.3 + langchain-core-1.9.3 + langchain-openai-1.8.8 + openai-3.66.0 + instructor + tiktoken + scikit-network 等约 40 包）；Python 3.13 兼容（隔离 venv 安装即成）。

---

## 2. 核心目标与范围

### 2.1 In Scope

| 模块 | 名称 | 优先级 | 一句话目标 |
|------|------|--------|-----------|
| P0 | 依赖与 API 探针 + 决策终裁 | 承诺（EV0） | 在主 `.venv` 核实目标 `ragas` 版本与现有 `langchain-core` / `pydantic` / `chromadb` 兼容性、确认真实 `evaluate()` 入参/出参与适配器接口，书面终裁 D1–D5 |
| P1 | 可选依赖与 Judge 桥接适配层 | 承诺（EV1） | `pyproject.toml` 登记 `[eval]` 可选依赖组；新增 `src/observability/evaluation/ragas_adapters.py` 将项目 `BaseLLM` / `BaseEmbedding` 桥接为 `ragas` 可接受的 Judge 对象 |
| P2 | RagasEvaluator 真实契约修复 | 承诺（EV2） | 修复 `ragas_evaluator.py`：支持真实 `EvaluationDataset`（同时保留可注入 `evaluate_fn` 测试钩子）、接受 `expected_answer` 作为参考答案、无参考答案降级指标策略（D4）、过滤 `NaN`/`Inf`、兼容 `EvaluationResult` 数值提取、提供 `is_ragas_available()` 预检 |
| P3 | EvalRunner 答案生成链路与容错 | 承诺（EV3） | `GoldenTestCase` 增可选 `expected_answer`、`QueryEvalResult` 增可选 `answer`；`AnswerGenerator` 提供同步 `generate()`（或复用 `build_messages` + `llm.chat`）；`EvalRunner` 补答案生成与 `contexts=[r.text ...]` 透传、空检索短路、评估失败保留 `retrieved_ids`、先预检再生成避免白烧 token |
| P4 | 配置与双入口（Web UI / CLI）统一装配 | 承诺（EV4） | 按 D1/D3 扩 `EvaluationConfig`（若需）、抽出共享装配函数供 `EvaluationService` 与 `scripts/evaluate.py` 共用、`EvaluatorFactory` 支持透传 Judge 适配器、修复 `scripts/evaluate.py` `render_report()` 对非检索指标的展示 |
| P5 | 参考答案题集补齐 | 承诺（EV5） | 按 D5 与 29 号规格 D5 纪律，据原文核对编写 5 条 `expected_answer` 并校验 loader 兼容 |
| P6 | 全量离线回归与文档回写 | 承诺（EV6） | 补齐 5 组离线单测（零网络、零真实 `ragas` 依赖）、全量禁网 pytest + `check_redlines.py` + 前端 checks 全绿、按 §7 回写常驻文档 |
| P7 | 门控真实端到端冒烟 | 门控（EV7，EV6 通过且安装 `[eval]` 后） | `RAG_LLM_INTEGRATION=1` 实跑 CLI 与 Web UI Evaluation 页（`backend=ragas`），验证三指标真实数值（非 `NaN`、区间 `[0, 1]`）并记录延迟/token 基线 |

### 2.2 Out of Scope（明确不做）

- **不改 `RagasEvaluator` 的 `answer` 必填校验语义**：直接调用 `RagasEvaluator.evaluate(..., answer=None/"")` 仍必须抛 `ValueError`（H1 既有测试契约）。
- **不改 `CustomEvaluator` 及三项工程指标语义**：`hit_rate` / `mrr` / `hit_at_k` 计算逻辑与输出逐字节不变。
- **不改 `POST /api/v1/evaluations` HTTP 契约与 Web UI 前端组件**：`EvaluationRequest` / `TaskModel` / `EvalReportView` / `EvalHistory` 均已动态消费指标键与错误列（源码核实 `EvalReportView.tsx:20-27`、`EvalHistory.tsx:114-121`），本规格不新增前端答案预览抽屉或进度条改版（如需后续单独立项）。
- **不覆盖 `scripts/evaluate.py --retrieval-mode agentic|hybrid+agentic`（`run_mode_eval`）**：该路径面向检索 A/B 对比（S3.1），不在本规格改造范围内。
- **不回改任何已冻结规格**：尤其不修改 [29_GOLDEN_SET_REFRESH_SPEC_frozen.md](29_GOLDEN_SET_REFRESH_SPEC_frozen.md) 正文，也不修改原历史 fixture [golden_test_set.json](../../tests/fixtures/golden_test_set.json)。
- **不引入独立 Judge 模型配置节（`evaluation.judge_llm`）与其他框架（DeepEval 等）**：首期复用 `settings.llm` / `settings.embedding`，保持配置极简。
- **不把 `ragas` / `datasets` 引入主依赖或 CI 禁网环境**：离线单元测试永不依赖 `ragas` 已安装，永不触网。

---

## 3. 技术选型与模块设计

### 3.1 运行架构与数据流

```text
Web UI (EvaluationForm)              CLI (scripts/evaluate.py)
  POST /api/v1/evaluations             --evaluator ragas|composite|custom
            │                                      │
            ▼                                      ▼
   EvaluationService.run()              scripts/evaluate.py main()
            │                                      │
            └──────────────┬───────────────────────┘
                           ▼
        build_evaluation_runner(settings, backend)  ◄── 共享装配入口（零分裂）
          ├── 预检：若需 ragas，先校验 ragas 已安装 & LLM/Embedding 凭据可构造
          │        （失败即 fail-fast，绝不先生成答案再报 ImportError）
          ├── 按需经 LLMFactory.create(settings) + EmbeddingFactory.create(settings)
          │   构造 BaseLLM / BaseEmbedding
          ├── 经 ragas_adapters.py 桥接为 Ragas Judge (LLM + Embeddings)
          └── 装配 EvalRunner(settings, hybrid_search, evaluator, answer_generator?)
                           │
                           ▼  逐条 case（单条异常隔离）
        ┌──────────────────────────────────────────────────────────┐
        │ 1. HybridSearch.search(query, top_k, filters, trace)     │
        │    → results: list[RetrievalResult] (含 .chunk_id/.text) │
        │                                                          │
        │ 2. 若本次评估需要答案（answer_generator 已装配）：          │
        │    - 空检索短路：results 为空 → 不调 LLM，按 §3.3 语义处理   │
        │    - 非空：AnswerGenerator.generate(query, results)       │
        │      (复用 select() + build_messages() + BaseLLM.chat()) │
        │      → answer: str, contexts: [r.text for r in selected] │
        │                                                          │
        │ 3. evaluator.evaluate(query, retrieved_ids, golden_ids,  │
        │      top_k=top_k, trace=trace, answer=..., contexts=..., │
        │      expected_answer=case.expected_answer)               │
        │    ├── CustomEvaluator：忽略扩展 kwargs，算三项工程指标     │
        │    └── RagasEvaluator：                                  │
        │        • 组装 EvaluationDataset（含 reference 或降级指标）  │
        │        • 调用 ragas.evaluate(dataset, metrics, llm, emb) │
        │        • 提取有限浮点（过滤 NaN/Inf/非数值）                │
        │                                                          │
        │ 4. 评估阶段异常时保留已拿到的 retrieved_ids + 记录 error   │
        └──────────────────────────────────────────────────────────┘
                           │
                           ▼
             EvalReport(total, evaluated, failed, metrics, per_query)
```

### 3.2 关键选型与取舍

1. **Judge 桥接方案：自建轻量适配器 `ragas_adapters.py`（包装 `BaseLLM` / `BaseEmbedding`） vs 引入 `langchain-openai` 重建 client**
   - **采用前者**。原因：(a) 主 `.venv` 无 `langchain-openai`，但已有 `langchain-core` 与完整的 `LLMFactory` / `EmbeddingFactory`（支持 `openai` / `azure` / `deepseek` / `ollama`）；(b) 项目 `config/settings.yaml` 实际使用 DeepSeek LLM 与 OpenCode Go Embedding（依赖 `dimensions: 2048` 与防 Cloudflare 1010 的 `extra_headers: {User-Agent: ...}`），复用项目既有客户端可 100% 保留这些参数而无需维护两套 HTTP 配置；(c) 适配器内部实现同步与异步桥接（同步 `BaseLLM.chat()` / `BaseEmbedding.embed()` 经 `asyncio.to_thread` 供 ragas 异步协程调用，具体基类以 EV0 实测 `ragas` 版本为准，如 `BaseRagasLLM` / `BaseRagasEmbeddings` 或 `LangchainLLMWrapper` 包装最小 `langchain_core` 子类）。
2. **答案生成复用：`AnswerGenerator` 同步生成 vs 为评估另写独立 Prompt**
   - **采用前者**。`AnswerGenerator`（[answer_generator.py](../../src/core/chat/answer_generator.py)）已封装 `max_context_chunks` 截断、引用编号上下文渲染（`build_context`）与生产 prompt（[chat_answer.txt](../../config/prompts/chat_answer.txt)）。RAGAS 评估的是「本 RAG 系统真实回答的质量」，答案保留 `[n]` 引用标记与生产行为完全同源；且 `contexts` 与送入 LLM 的 `AnswerGenerator.select(results)` 严格对齐，避免「生成看了前 8 条、RAGAS 评了前 10 条」导致 `faithfulness` 误判。
3. **依赖部署形态：`pyproject.toml` 可选依赖组 `[eval]` vs 独立 HTTP sidecar**
   - **采用前者**。与 `sirchmunk` / `pageindex` / `paddleocr` 不同，`ragas` 不存在 C++ 运行时冲突或事件循环进程污染，仅在用户主动触发评估时运行；归入 `[project.optional-dependencies]` 的 `eval` 组（与 `rerank` / `ingest-formats` 同例），不进主依赖、不进 CI 禁网环境，保持未安装时零导入成本与可读 `ImportError` 提示。若 EV0 实测发现 `ragas` 与主 `.venv` 存在不可解的依赖冲突（如 `pydantic` / `langchain-core` 版本锁死冲突），则在 EV0 门暂停并改评 sidecar 或降级方案。
4. **预检顺序：先校验 `ragas` 与凭据，再生成答案 vs 跑起来遇到报错再说**
   - **采用前者**。若未安装 `ragas` 或 API Key 占位符 `${...}` 未解析，绝不能先循环调 5 次答案生成 LLM 消耗 token 后才在 `RagasEvaluator` 报 `ImportError` / 鉴权失败。预检在构建评估栈阶段（或单条生成前）即快速失败并给出明确修复提示（如 `pip install -e ".[eval]"` 或缺失的环境变量名）。

### 3.3 模块契约设计

1. **可选依赖组（[pyproject.toml](../../pyproject.toml)）**
   - `[project.optional-dependencies]` 新增 `eval` 组（版本约束由 EV0 实测后锁定），注释标明不进主依赖与 CI。
2. **Judge 桥接适配层（新增 `src/observability/evaluation/ragas_adapters.py`）**
   - 提供 `RagasLLMAdapter` / `RagasEmbeddingsAdapter`（或等价工厂函数 `build_ragas_llm(llm: BaseLLM)` / `build_ragas_embeddings(embedding: BaseEmbedding)`）：
     - 延迟导入 `ragas` / `langchain_core` 相关基类，模块顶层导入不要求安装 `ragas`；
     - **接口契约（EV0 实测锁定，ragas 0.4.4）**：LLM 侧实现 `BaseRagasLLM`（dataclass）的 `generate_text(prompt: PromptValue, n=1, temperature, stop, callbacks) -> LLMResult`、`agenerate_text(...)` 与 `is_finished(response: LLMResult) -> bool`，其中 `LLMResult` 自 `langchain_core.language_models.llms` 导入、`prompt.to_string()` 得到纯文本后调 `BaseLLM.chat()`（返回 `ChatMessage`，取 `.content`）；Embeddings 侧实现 `BaseRagasEmbeddings` 的 `embed_documents(texts) -> list[list[float]]` / `embed_query(text) -> list[float]` 及对应 `aembed_*`（异步经 `asyncio.to_thread` 包装同步 `BaseEmbedding.embed()`）；`LangchainLLMWrapper` / `LangchainEmbeddingsWrapper` 在 0.4.4 已是弃用 stub，不作桥接方案；
     - 不在错误消息或日志中泄露 API Key。
3. **RagasEvaluator 修复（[ragas_evaluator.py](../../src/observability/evaluation/ragas_evaluator.py)）**
   - 新增辅助函数 `is_ragas_available() -> bool`（通过 `importlib.util.find_spec("ragas")` 轻量探测，不触发重型导入）；
   - `evaluate(..., **kwargs)` 契约：
     - 保留 `query` / `retrieved_ids` / `answer` 既有校验（缺 `answer` 仍抛 `ValueError`，兼容 H1 单测）；
     - 新增可选 `expected_answer: str | None = None`（经 `kwargs` 传入，须为 `str` 或 `None`，非 `str` 抛 `TypeError`）；
     - **参考答案口径（D4）**：仅当 `expected_answer` 为非空字符串时将其作为 `ground_truth` / `reference` 传给 ragas；未提供时绝不把 `golden_ids` 当文本参考答案，按 D4 选定无参考指标子集（如 `faithfulness` + `answer_relevancy`，或配无参考 `context_precision`）；
     - **数据集构造（EV0 实测锁定，ragas 0.4.4）**：当使用默认 `_default_evaluate_fn` 时，把单条样本转换为 `EvaluationDataset([SingleTurnSample(user_input=query, response=answer, retrieved_contexts=contexts, reference=expected_answer?)])`；当调用方注入自定义 `evaluate_fn` 时保持清晰的结构化入参契约（并同步更新 §4.2 标注的对应单测）；
     - **结果提取与 `NaN` 过滤**：结果类为 `ragas.dataset_schema.EvaluationResult`（顶层 `ragas.EvaluationResult` 不可导入），统一兼容 `dict` 与 `EvaluationResult`（后者取 `.scores`，即 `list[dict[str, Any]]`，并兼容单元素列表取值如 `[0.85]` → `0.85`）；使用 `math.isfinite(val)` 严格过滤 `NaN` / `±Inf` / 非数值（**EV0 冒烟已实证**：`raise_exceptions=False` 下 judge 解析失败即产出全 `NaN` scores），确保返回值全部为有限 `float`；若全部指标因 `NaN` 或 judge 异常被过滤导致结果为空，抛出可读 `RuntimeError`（避免静默返回空 `{}` 被误算为成功且拉低聚合分母）。指标对象沿用 `ragas.metrics` legacy 路径（0.4.4 可用、标弃用，与 `BaseRagasLLM` 接口匹配；`ragas.metrics.collections` 迁移至 v1.0 遗留，见 §5 备注）。
4. **答案生成与 EvalRunner（[answer_generator.py](../../src/core/chat/answer_generator.py) + [eval_runner.py](../../src/observability/evaluation/eval_runner.py)）**
   - `AnswerGenerator` 新增同步方法 `generate(question, results, *, history=(), trace=None, **llm_kwargs) -> str`：空检索直接返回 `NOT_FOUND_MESSAGE` 且不调 LLM；非空则复用 `build_messages()` 调 `self._llm.chat(messages, trace=trace, **llm_kwargs).content`；
   - `GoldenTestCase` 新增可选字段 `expected_answer: str | None = None`；`load_golden_test_set()` 对其做类型校验（缺省 `None`，存在则须为 `str`，非 `str` 抛 `ValueError`），完全兼容不含该字段的既有题集；
   - `QueryEvalResult` 新增可选字段 `answer: str | None = None`；`to_dict()` 保持既有 5 键不变，仅当 `answer is not None` 时额外包含 `"answer": self.answer`（或始终包含但对前端 `normalizeEvalReport` 完全透明——前端按白名单字段解析，忽略多余键）；
   - `EvalRunner.__init__(self, settings, hybrid_search=None, evaluator=None, *, answer_generator=None)`：
     - `answer_generator` 默认 `None`（保持零回归与既有 `EvalRunner(settings=object(), ...)` 单测兼容）；
     - `run()` 流程：
       1. `results = self._hybrid_search.search(...)` → 立即拿到 `retrieved_ids = [r.chunk_id for r in results]`；
       2. 若 `self._answer_generator is not None`：
          - `selected = self._answer_generator.select(results)`；
          - **空检索边界**：若 `selected` 为空，不调用 LLM（`answer = NOT_FOUND_MESSAGE`、`contexts = []`）；对纯 `custom` 指标正常评 0，对 `ragas` 由评估器给出可读错误或明确空上下文处理，不在空上下文上浪费 Judge token；
          - 非空则 `answer = self._answer_generator.generate(case.query, selected, trace=trace)`，`contexts = [r.text for r in selected]`；
       3. 调用 `self._evaluator.evaluate(case.query, retrieved_ids, case.expected_chunk_ids, top_k=top_k, trace=trace, **eval_kwargs)`（`eval_kwargs` 按需传 `answer`、`contexts`、`expected_answer`）；
       4. 评估阶段抛异常时，单条隔离记录 `error=str(exc)`，**保留已检索到的 `retrieved_ids`（以及已生成的 `answer`）**，仅在检索本身失败时 `retrieved_ids=[]`；
       5. 指标均值聚合按**各指标实际出现的有效条数**（或成功条数）计算，不混入 `NaN`。
5. **配置模型与共享装配（[settings.py](../../src/core/settings.py) + [evaluation_service.py](../../src/observability/dashboard/services/evaluation_service.py) + [scripts/evaluate.py](../../scripts/evaluate.py) + [evaluator_factory.py](../../src/libs/evaluator/evaluator_factory.py)）**
   - `EvaluationConfig`（若 D1 选择显式配置开关）：扩 `_build_evaluation` 白名单（如 `ragas_answer_generation: bool = False` 或嵌套可选节 `ragas:`，全字段有默认值，缺失时不破坏任何既有 `settings.yaml` 与 `test_config_loading.py`）；
   - 凭据前置校验：检查 `settings.llm` / `settings.embedding` 对应 provider 的 API Key 是否仍为未解析占位符 `${...}`（复用 `settings.py` 既有未解析判定模式），缺失时抛出带环境变量名提示的可读 `ValueError`；
   - 共享装配入口（放 `src/observability/evaluation/` 或 `evaluation_service.py` 导出，注意遵守服务层不直接顶层 import 核心组件的惰性导入约定）：
     - `EvaluationService` 与 `scripts/evaluate.py` 的 `build_runner()` 共用同一装配逻辑，消除双入口分裂；
     - **既有单测构造兼容**：当后端不需要答案生成（如 `backend="custom"`）时，`_default_runner_factory` 维持 `EvalRunner(settings, hybrid_search=HybridSearch(settings), evaluator=evaluator)` 三参调用，避免破坏 `test_evaluation_service.py:208` 的 `FakeEvalRunner` 签名；
     - `EvaluatorFactory.create("ragas", **kwargs)` 已支持透传 `llm=` / `embeddings=`，同时提供 `EvaluatorFactory.create_from_settings(settings, ...)` 按后端名仅向 `ragas` 透传 Judge 参数（不传给 `custom`）；
   - `scripts/evaluate.py` 的 `render_report()`：
     - 若 `q.error` 存在显示 `✗ error`；
     - 否则若 `hit_rate` 存在沿用 `✓ hit` / `✗ miss` + `mrr=...`；
     - 若无 `hit_rate`（纯 `ragas` 模式）显示 `✓ ok` 并打印逐条指标（如 `faithfulness=0.900  answer_relevancy=0.850 ...`）。
6. **评估题集（EV5）**
   - 不修改原历史文件 [golden_test_set.json](../../tests/fixtures/golden_test_set.json)；
   - 按 D5 终裁结果，从 Chroma 对应 `expected_chunk_ids` 原文人工核对编写 5 条简洁准确的 `expected_answer`，记录标注来源与日期到 `metadata`。

---

## 4. 测试方案

### 4.1 离线确定性测试与门控真实验证

- **离线确定性测试（默认 `pytest tests -q` 与 CI 禁网门必跑，零网络、零真实模型、零 `ragas` 安装依赖）**：
  - `tests/unit/test_ragas_adapters.py`（新增）：用 fake `BaseLLM` / fake `BaseEmbedding`（及 monkeypatch stub ragas/langchain 基类）测试同步/异步调用透传、空响应/异常传播、`embed_documents`（批量）与 `embed_query`（单文本）两个入口（EV0 实证 `BaseRagasEmbeddings` 的 langchain 风格接口）、以及未安装 `ragas` 时模块可导入且实例化抛带 `pip install` 提示的 `ImportError`。
  - `tests/unit/test_ragas_evaluator.py`（扩展）：覆盖 `expected_answer` 传入与缺省降级指标（D4）、`NaN`/`±Inf`/单元素列表/类 `EvaluationResult` 对象的提取与过滤、全 `NaN` 失败提示、`is_ragas_available()` 探针、原有 fail-fast 与优雅降级断言继续全绿。
  - `tests/unit/test_eval_runner.py`（扩展）：覆盖 `expected_answer` 解析与类型校验、注入 fake `AnswerGenerator`（或 fake `BaseLLM`）生成答案并传 `contexts=[r.text ...]`、空检索短路不调 LLM、评估阶段失败保留 `retrieved_ids`、检索失败仍置空 `retrieved_ids`、`QueryEvalResult.answer` 序列化向后兼容、裸 `settings=object()` 兼容。
  - `tests/unit/test_evaluation_service.py` & `tests/unit/test_evaluate_entry.py`（扩展）：覆盖 `ragas` 后端装配与预检拦截（未装 `ragas` / API Key 未解析时先拦截不烧 LLM）、`composite` 按 D1 行为、CLI `build_runner` 与 `EvaluationService` 同源、`render_report` 纯 `ragas` 报告不误标 `✗ miss`。
  - `tests/unit/test_answer_generator.py`（扩展）：覆盖新增同步 `AnswerGenerator.generate()`（非空命中与空检索短路）。
  - 全量 CI 等价验证：`NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1` 与 `python scripts/check_redlines.py` 与 `(cd frontend && npm run typecheck && npm run lint && npm test)`。
- **门控真实验证（`RAG_LLM_INTEGRATION=1`，默认跳过，不进 CI）**：
  - 新增门控集成测试 `tests/integration/test_ragas_integration.py`（依赖 `RAG_LLM_INTEGRATION=1` 且 `is_ragas_available()` 为真，否则 `pytest.skip`）；
  - 使用项目真实 `settings.llm` + `settings.embedding` 跑单条/小批样本，断言返回非空有限浮点指标且范围在 `[0.0, 1.0]`；
  - EV7 手动端到端验收：CLI（`python scripts/evaluate.py --test-set <题集> --collection eval --evaluator ragas`）与 Web UI Evaluation 页（`backend=ragas`）实跑 5 条用例，确认 `evaluated=5 / failed=0`、三指标正常落盘展示，记录总耗时与估算 token 消耗。

### 4.2 既有测试语义清单（本规格不得破坏）

| 测试文件 | 既有锁定语义 | 本规格保护措施 |
|----------|-------------|---------------|
| [tests/unit/test_ragas_evaluator.py](../../tests/unit/test_ragas_evaluator.py) | 构造不触发 `import ragas`；缺失 `ragas` 时 `evaluate` 抛含 `RAGAS_INSTALL_HINT` 的 `ImportError`；缺 `answer` 抛 `ValueError`；`top_k` 截断 `contexts`；无 `llm`/`embeddings` 时不向 `evaluate_fn` 传对应键 | 全部保留；EV2 契约升级（EV2 已交付）实际同步的断言：数据集形态共 3 条（`test_dataset_passed_to_evaluate_fn` / `test_contexts_default_fallback_to_retrieved_ids` / `test_top_k_truncates_contexts`，字段名换为 SingleTurnSample 形态、contexts 扁平化，fallback 与截断行为语义不变）+ `test_ragas_missing_raises_import_error_with_hint` 的 `match` 加 `re.escape`（hint 含正则元字符）；其余校验语义零削弱 |
| [tests/unit/test_eval_runner.py](../../tests/unit/test_eval_runner.py) | `EvalRunner(settings=object(), hybrid_search=..., evaluator=CustomEvaluator())` 可构造运行；缺省 evaluator 为 `CustomEvaluator`；检索失败时 `retrieved_ids=[]` 且单条隔离不中断批次；`expected_sources` 可选 | `answer_generator` 缺省 `None`；不访问 `settings` 内部属性除非显式装配；检索失败仍记 `retrieved_ids=[]` |
| [tests/unit/test_evaluation_service.py](../../tests/unit/test_evaluation_service.py) | `EVALUATOR_BACKENDS == ("composite", "custom", "ragas")`；`FakeEvalRunner.__init__(self, s, hybrid_search=None, evaluator=None)` 仅收三参；`test_set_exists` 路径预检语义不变；无 Streamlit import | `custom` 路径保持原三参构造调用；`EVALUATOR_BACKENDS` 与 `test_set_exists` 契约不变；**EV4 勘误（经用户授权，2026-12-10）**：3 条既有测试按新契约升级——`test_ragas` 与 `test_backend_selects_evaluator[ragas]` stub `assembly.build_ragas_judge`（ragas 后端现装配 Judge，离线主 venv 未装 ragas 须 stub 预检）；`test_composite_combines_settings_backends` 期望成员改为过滤 ragas（D1-a 默认 `ragas.enabled=false` 跳过 ragas 成员），零语义削弱（新契约由 `test_evaluation_assembly.py` 正反覆盖） |
| [tests/unit/test_composite_evaluator.py](../../tests/unit/test_composite_evaluator.py) | `CompositeEvaluator.from_settings(settings)` 离线可构造（不因未装 `ragas` 在构造期报错）；单 evaluator 失败隔离写入 `last_errors` | `EvaluatorFactory.create("ragas")` 构造期保持零网络零导入，预检仅在执行前触发 |
| [tests/unit/test_evaluate_entry.py](../../tests/unit/test_evaluate_entry.py) | 默认 `--evaluator composite`；退出码 `0/1/2` 语义；`hit_rate` 存在时 `render_report` 渲染格式不变 | 仅当 `hit_rate` 不存在时启用非检索指标渲染分支 |
| `tests/integration/test_api_write.py` + `frontend/e2e/evaluation.spec.ts` | `POST /api/v1/evaluations` 的 `202 / 409 / 422` 语义与 `TaskModel` 状态流转不变 | 不改 API 路由状态码、请求体 schema 与前端契约 |

---

## 5. 任务排期与进度跟踪

| 编号 | 任务 | 验收标准 | 状态 |
|------|------|----------|------|
| EV0 | 依赖/API 探针与 D1–D5 终裁 | 在本机 `.venv`（或隔离测试 venv）验证目标 `ragas` 版本与主 venv 依赖兼容性，实证 `ragas.evaluate()` 入参（`EvaluationDataset`）、出参（`EvaluationResult`）、Judge LLM/Embedding 接口及无参考指标可用性；将 D1–D5 书面裁决回填至 §1.4 与本节备注 | 已完成（2026-12-10：隔离 venv 安装 ragas 0.4.4 + 主 venv dry-run 零冲突；API 探针与离线 fake-judge 冒烟全记录于 §1.4「EV0 探针实证记录」；D1–D5 五项经用户裁决按推荐口径终裁） |
| EV1 | `[eval]` 可选依赖与 `ragas_adapters.py` | `pyproject.toml` 新增 `[eval]` 可选依赖组；新增 `src/observability/evaluation/ragas_adapters.py` 桥接 `BaseLLM` / `BaseEmbedding`（顶层零 `ragas` 导入）；新增 `tests/unit/test_ragas_adapters.py` 离线全绿 | 已完成（2026-12-10：`eval = ["ragas==0.4.4"]` 按 D2 登记；`build_ragas_llm` / `build_ragas_embeddings` 按 EV0 锁定接口实现，stub 驱动离线单测 10/10 绿，Fix-Rounds 2——工厂改鸭子类型 `chat`/`embed` 可调用校验以兼容任意契约后端） |
| EV2 | `RagasEvaluator` 真实契约修复 | `ragas_evaluator.py` 实现 `is_ragas_available()`、`expected_answer` 参考答案、无参考指标降级（D4）、真实 `EvaluationDataset` 构造、`NaN`/`Inf` 过滤与 `EvaluationResult` 提取；`test_ragas_evaluator.py` 全绿且保留优雅降级与 `answer` 必填校验 | 已完成（2026-12-10：数据集契约升级为 SingleTurnSample 字段名（`user_input`/`response`/`contexts`/`reference`，golden chunk id 退出数据集）；D4 默认指标按 `expected_answer` 选择；dict 路径保持 H1 空 `{}` 语义、`EvaluationResult` 路径全过滤抛 `RuntimeError`；`test_ragas_evaluator.py` 26/26 绿。契约升级的测试同步范围较 §4.2 预估（仅 1 条）扩大：dataset 形态断言共 3 条（dataset_passed / contexts_fallback / top_k_truncate）+ `RAGAS_INSTALL_HINT` 新值正则需 `re.escape`（1 条），行为语义零削弱；另经用户授权修正确认 1 条新增用例的断言缺陷（无参考 metric 对象按 `.name` 而非同一性比较）。注：`test_evaluation_service.py` / `test_composite_evaluator.py` 各 1 例失败为工作树未提交 `settings.yaml`（`ingestion.ocr` 节）所致，stash 对照实证与本任务无关） |
| EV3 | `AnswerGenerator.generate()` 与 `EvalRunner` 答案生成链路 | `AnswerGenerator` 新增同步 `generate()`；`GoldenTestCase` 支持可选 `expected_answer`、`QueryEvalResult` 支持可选 `answer`；`EvalRunner` 完成答案生成、真 `contexts` 透传、空检索短路与评估失败保留 `retrieved_ids`；`test_eval_runner.py` + `test_answer_generator.py` 全绿 | 已完成（2026-12-10：`generate()` 与 `stream()` 同源（同 build_messages、空检索短路返回 `NOT_FOUND_MESSAGE` 不调 LLM）；`EvalRunner` 检索/评估两阶段拆分 try——检索失败仍置空 `retrieved_ids`，评估失败保留 `retrieved_ids` + `answer`；未装配 generator 时 custom 路径零 kwargs、`to_dict()` 保持 5 键契约；`test_eval_runner.py` + `test_answer_generator.py` 43/43 绿，chat engine / ragas / adapters / composite 回归绿（composite 1 例失败为工作树 settings.yaml 已知问题）） |
| EV4 | 配置与 Web UI / CLI 双入口统一装配 | 按 D1/D3 扩 `EvaluationConfig`（若需）；抽取共享装配与前置可用性/凭据校验供 `EvaluationService` 与 `scripts/evaluate.py` 共用；`EvaluatorFactory` 支持 Judge 参数透传；修复 `scripts/evaluate.py` `render_report()`；`test_evaluation_service.py` + `test_evaluate_entry.py` + `test_composite_evaluator.py` + `test_config_loading.py` 全绿 | 已完成（2026-12-10：`EvaluationConfig.ragas` 按 D1-a 新增（`enabled` 默认 false，非法值/未知键报 `ConfigError`）；新增 `src/observability/evaluation/assembly.py` 单一装配源（`preflight_ragas` fail-fast 不烧答案 token、`build_ragas_judge` 复用 `settings.llm/embedding` 经工厂+适配器、`evaluator_for_backend`、`build_default_runner` 按需注入 `AnswerGenerator`）；`EvaluationService` 与 CLI `build_runner` 均委托 assembly，`EvaluatorFactory` 经既有 `**kwargs` 透传 Judge（`_custom_ctor` 忽略、`_ragas_ctor` 转发，零工厂改动）；`render_report` 三态（error → `✗ error`，有 `hit_rate` 沿用 hit/miss，纯 ragas → `✓ ok` + 逐条指标）；新增 `test_evaluation_assembly.py` 16/16 绿（含真实工厂路径 composite 双态）；受影响套件 stash 对照全绿；全量 `pytest tests/unit` 3476 passed / 2 failed（`test_chat_auto_mode.py` 2 例 `'timeout' == 'unreachable'` 网络计时不稳定，回退至 EV3 HEAD 复现与本任务无关）；Fix-Rounds 2——第 1 轮修正新增测试自身替身缺陷（monkeypatch 模块 `__dict__` 只读、替身缺构造参数），第 2 轮经用户授权按新契约升级 `test_evaluation_service.py` 既有 3 条（见 §4.2 勘误）） |
| EV5 | 评估题集 `expected_answer` 补齐 | 按 D5 与 29 号规格 D5 纪律，据 Chroma 原文人工核对编写 5 条 `expected_answer`（不动原 `golden_test_set.json`）；`load_golden_test_set` 加载校验通过 | 已完成（2026-12-10：5 条 `expected_answer` 逐条据 bound_index 索引版本中对应 expected_chunk_ids 的 `chroma:document` 原文撰写并核对——①llm/embedding azure+gpt-4o/ada-002 配置表 ②BM25 TF/IDF+概率检索模型+jieba+rank_bm25 ③固定长度/递归字符/语义/Markdown 四种分块方法 ④hybrid dense+sparse 融合经 cross-encoder 合并重排（原文无 "RRF" 字样，答案不含该词）⑤PDF loader 测试样例用途；增补 `metadata.expected_answers_note` 记录标注来源；query / expected_chunk_ids / expected_sources / bound_index 逐字段与 git HEAD 对照零改动；loader 加载 5/5 OK、sqlite join 实证 id 存在且 collection=eval；受影响套件 stash 对照 65/65 绿。Fix-Rounds 0） |
| EV6 | 全量离线回归与文档回写 | CI 等价禁网 `pytest tests` 全绿、`python scripts/check_redlines.py` 0 违规、前端 `typecheck + lint + test` 全绿；§7 回写清单（`USAGE_GUIDE.md`、`README.md`、`docs/MOC.md`）同步完成；`test_docs_links.py` + `test_spec_structure.py` 全绿 | 已完成（2026-12-10：CI 等价禁网全量 `pytest tests` **3852 passed / 35 skipped / 1 xfailed**（exit 0），未安装与安装 `[eval]`（ragas 0.4.4，`langchain-core 1.5.4→1.9.3` 升级实际发生）后各一轮、进度逐字符完全一致——D2 附带条件的切分 drift guard（`test_document_chunker` / `test_query_processor` / ingest drift guards）零漂移；`check_redlines.py` 0 violations；docs + skill 守卫 40/40；前端 `typecheck` / `lint` / `vitest` 290/290 全绿（Node 26）；§7 回写完成（USAGE_GUIDE §2.6 三后端选用 + `[eval]` 安装命令 + D1 费用提示 + 门控冒烟命令、README 导航表状态 + 安装节 `[eval]` + Ragas 排障条目订正（旧文「自动降级」已过时，现为 preflight 快速报错）、MOC specs/ 分区说明回填；AGENTS.md 按纪律留待冻结后）；docs/frozen/ 零改动；另修正 EV4 新增测试 1 处 `SyntaxWarning`（非 raw 正则串，`-W error::SyntaxWarning` 实证消除）。Fix-Rounds 0） |
| EV7 | 门控真实端到端冒烟（门控：EV6 通过且安装 `[eval]` 后） | `RAG_LLM_INTEGRATION=1` 跑通 `tests/integration/test_ragas_integration.py`；CLI 与 Web UI Evaluation 页选 `ragas` 实跑 5 条用例均 `evaluated=5 / failed=0`、三指标为 `[0, 1]` 有限数值；实测分数、延迟与估算 token 回填本节备注 | 已完成（2026-12-10，经用户显式批准消耗真实 token；judge 复用 `settings.llm`（DeepSeek `deepseek-flash`）+ `settings.embedding`（OpenCode `qwen3-embedding-8b`））：①新增门控集成测试 `tests/integration/test_ragas_integration.py`（双门控 `RAG_LLM_INTEGRATION=1` + `is_ragas_available()`，未装/未开时 skip 已实证；固定小样本自包含、不依赖本地索引），真实链路 **2/2 passed（47.6s）**，含参考三指标与无参考三指标（D4：`faithfulness`+`answer_relevancy`+`llm_context_precision_without_reference`）均为有限浮点且在 [0,1]；②CLI 实跑 `--evaluator ragas --collection eval` 5 条用例：**evaluated=5 / failed=0**，均值 faithfulness 0.9592 / answer_relevancy 0.8231 / context_precision 0.9423，5 条 golden chunk 全部进 top-5，`render_report` 以 `✓ ok` 渲染（EV4 修复可见）；③Web UI 同源 API（`POST /api/v1/evaluations` `backend=ragas`，分支代码起独立 8601 实例，不动用户 8600 旧代码实例）实跑：**evaluated=5 / failed=0**，均值 faithfulness 0.9580 / answer_relevancy 0.8418 / context_precision 0.8866，5/5 golden hit，真实生成答案 359–1594 字符含 `[n]` 引用。延迟实测：固定双样本 47.6s；5 条端到端约 5 分钟（检索 + 答案生成 + 3 指标 Judge）。token 估算（无逐项计量，按量级）：每条 1 次答案生成 + 3 组 Judge 调用，全套 5 条约 20–40 次 LLM 请求 + 15 次左右 embedding 查询，单次完整评估成本为「分」级美元量级。另实证：用户 8600 端口运行中的旧代码 Web UI 实例复现原始缺陷（恒报 non-empty 'answer'），需重启到本分支代码后消失） |

> 进度备注：交付后在各任务下回填状态与关键实测数据；全部收口后本规格移入 `docs/frozen/` 分配编号，并同步更新 `docs/MOC.md`、`README.md` 与 `AGENTS.md`。遗留备忘：`ragas.metrics` legacy 指标在 ragas v1.0 移除，届时需迁移至 `ragas.metrics.collections`（`InstructorBaseRagasLLM` 接口，见 §1.4 探针记录）；安装 `[eval]` 组升级 `langchain-core 1.5.4→1.9.3` 后须重跑摄取切分 drift guard 与全量禁网 pytest（D2 终裁附带条件）。

---

## 6. 验收清单

- [x] EV0 完成，D1–D5 全部书面裁决落盘（2026-12-10），目标 `ragas 0.4.4` 与主 venv 依赖经 dry-run 实证无冲突
- [x] 未安装 `ragas` 时选择 `backend=ragas` 快速返回可读安装提示（`pip install -e ".[eval]"`），**不**消耗答案生成 LLM token（EV4 `preflight_ragas`：装配期预检先于答案生成，单测实证）
- [x] API Key 占位符未解析时选择 `backend=ragas` 快速返回可读凭据错误，不泄露密文（EV4 `_require_resolvable_credentials`，单测实证不回显 `${...}` 原文）
- [x] `backend=custom` 与离线测试路径行为零回归（零网络、零 token、三项工程指标逐字节不变）（EV4：custom 保持原三参构造，受影响套件 stash 对照全绿）
- [x] 安装 `[eval]` 并开启 `RAG_LLM_INTEGRATION=1` 后，CLI 与 Web UI Evaluation 页选 `ragas` 均能跑出 `evaluated=5 / failed=0` 及有限数值的 `faithfulness` / `answer_relevancy` / `context_precision`（EV7，2026-12-10，经用户显式批准：门控集成测试 2/2、CLI 5/5 evaluated=5/failed=0、Web UI 同源 API（分支代码 8601 实例）evaluated=5/failed=0，全部指标有限且在 [0,1]；实测分数见 §5 EV7 行）（EV7，待用户显式确认消耗真实 token 后执行）
- [x] `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`、`python scripts/check_redlines.py`、`pytest tests/unit/test_docs_links.py tests/unit/test_spec_structure.py` 及前端 `typecheck / lint / test` 全绿（EV6，2026-12-10：全量禁网 **3852 passed / 35 skipped / 1 xfailed**，安装 `[eval]` 前后各一轮逐字相同（exit 0）；`check_redlines.py` 0 violations；docs + skill 守卫 40/40；前端 typecheck ✓ / lint ✓ / vitest **290/290**）
- [x] 回写清单（§7）全部完成，未修改任何 `docs/frozen/` 已冻结文档（EV6：USAGE_GUIDE §2.6 三后端选用 + `[eval]` 安装与 D1 费用提示；README 导航表状态 + 安装节可选依赖 + 排障条目订正；MOC specs/ 分区说明进度回填；AGENTS.md 按 §7 纪律留待冻结后）

---

## 7. 实现合入后的回写清单

- [docs/reference/USAGE_GUIDE.md](../reference/USAGE_GUIDE.md)：更新 Evaluation 章节（`[eval]` 可选依赖安装命令、`custom` / `ragas` / `composite` 三后端选用说明、D1 开关与费用/耗时提示、门控冒烟命令）
- `README.md`：更新「开发文档」导航表状态与可选依赖说明（`pip install -e ".[eval]"`）
- [docs/MOC.md](../MOC.md)：任务推进与冻结时更新 `specs/` → `frozen/` 分区索引与文档谱系表
- `AGENTS.md`：仅在本规格**冻结**后新增一条「改动评估/RAGAS 链路前先读」映射条目（开发中不改 `AGENTS.md`）

---

## 8. 隐私注记

- **暴露面**：不新增公开 HTTP 路由，不改变 `POST /api/v1/evaluations` 的鉴权与访问边界（遵循 `api.api_token` 与 loopback 绑定策略）。`QueryEvalResult` 可选落盘的 `answer` 字段存入本地 `data/db/tasks.db`（与现有 `query` / `retrieved_ids` 同库同边界，不对外公开）。
- **外发边界**：启用 `ragas` 评估时，以下数据将外发至 `config/settings.yaml` 配置的第三方服务：
  - 发往 `settings.llm` 端点（当前为 DeepSeek API）：测试集 `query`、检索命中的文档 chunk 原文（`contexts`）、生成的 `answer` 及题集参考答案 `expected_answer`（用于答案生成与 `faithfulness` / `answer_relevancy` / `context_precision` Judge 评分）；
  - 发往 `settings.embedding` 端点（当前为 OpenCode Go 端点）：`query` 与 RAGAS 反推问题文本（用于 `answer_relevancy` 语义相似度计算）。
  - 用户显式发起 `backend=ragas` 评估（或在 D1 配置中主动启用 `composite` 的 RAGAS 路径）即视为接受上述外发；若不希望文档原文离开本机，请使用纯本地 `backend=custom` 或将 `llm` / `embedding` 切至本地 `ollama`。
- **开关策略**：默认不安装 `[eval]` 可选依赖；`backend=custom` 与离线 pytest 永不触网；真实集成冒烟受 `RAG_LLM_INTEGRATION=1` 环境变量显式门控，默认跳过。
