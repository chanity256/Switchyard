# Plan: [TUS4] 评估链路用量（AnswerGenerator + RAGAS Judge → evaluation 阶段与 EvalReport）

Status: implemented

对应 TOKEN_USAGE_STATS_SPEC §3.3 评估两行、D8 落点、§4 TUS4 测试要点。TUS1 公共接口
（`normalize_usage` / `UsageAccumulator` / `EmbeddingResult` / `embed_with_usage`）按
TUS1 报告签名使用，不改 TUS1 文件。复杂任务（触及 core/chat 与 observability/evaluation
两个顶层包、改 QueryEvalResult / EvalReport 序列化契约）→ 本 plan 先行。

## Files

1. `src/core/chat/answer_generator.py` — `generate()` 新增 `last_usage`（每次调用前重置
   `None`；调用后取 `ChatResponse.usage` 经 `normalize_usage`）；`stream()` 不动。
2. `src/observability/evaluation/ragas_adapters.py` — `build_ragas_llm` /
   `build_ragas_embeddings` 增可选 `usage_accumulator`（缺省 `None` 与基线逐字节一致）；
   LLM 侧对每次 `chat()` 取 `usage` 经 `normalize_usage` 后 `acc.add`；Embedding 侧优先
   `embed_with_usage`（鸭子类型回退 `embed` / `embed_one`，保既有调用路径断言）；适配器
   经 `asyncio.to_thread` 并发，累加器自身线程安全。
3. `src/observability/evaluation/ragas_evaluator.py` — `evaluate()` 每题新建
   `UsageAccumulator`，对暴露 `set_usage_accumulator` 钩子的 judge 适配器挂载（duck-typing，
   fake 注入路径零影响），`try/finally` 复位；结束后合并 judge 累加：
   `evaluation.details["token_usage"] = {"generation": …, "judge": <累加器 details>}`（只增键，
   无值不出键），并暴露 `last_judge_usage`（归一 TokenUsage，R3 `last_*` 先例）交运行器。
4. `src/observability/evaluation/eval_runner.py` — `QueryEvalResult` 增可选
   `token_usage: {"generation" | "judge": TokenUsage}`（只在有值时出键，沿用 EV3 `answer`
   条件键先例，H3 五键不变）；`EvalReport` 增可选整批合计（同条件出键）；`run()` 读
   `answer_generator.last_usage`（空检索短路不读，防共享实例上一题残留串题）与
   `evaluator.last_judge_usage`，并把 generation 用量经 `generation_token_usage` kwarg 传给
   评估器供 trace details 使用（`CustomEvaluator` 吞掉，行为不变）。
5. 测试追加（只追加用例，不改既有断言）：`tests/unit/test_answer_generator.py`、
   `test_ragas_adapters.py`、`test_ragas_evaluator.py`、`test_eval_runner.py`。

## Order

answer_generator → ragas_adapters → ragas_evaluator → eval_runner → 测试 → 定向回归。

## Risks

- **既有测试语义**：`test_ragas_adapters.py` 锁定 `FakeEmbedding`（无 `embed_with_usage`）
  的 `embed` / `embed_one` 调用路径、`test_ragas_evaluator.py` 锁定 evaluation 阶段 details
  既有四键、`test_eval_runner.py` 锁定 H3 五键 + EV3 条件键 → 全部以「缺省 None = 基线
  逐字节一致」守住；新键一律条件出键。
- **共享实例串题**：`AnswerGenerator.last_usage` / `evaluator.last_judge_usage` 为实例状态，
  与 `last_fallback` / `last_input_tokens` 同级风险（R3）；runner 在短路分支不读
  `last_usage`，评估器每题覆盖写，缓解串题。
- **并发确定性**：累加在 `UsageAccumulator` 锁内完成（TUS1 已测 8×50 并发）；本任务补
  适配器经 evaluate_fn 驱动的并发累加确定性用例。

## Verification

- 定向禁网：`test_answer_generator.py + test_ragas_adapters.py + test_ragas_evaluator.py +
  test_eval_runner.py + test_composite_evaluator.py + test_evaluation_assembly.py +
  test_evaluation_service.py + test_evaluate_entry.py + test_evaluate_modes.py` 全绿。
- 红线 `check_redlines.py` 0 违规；全量禁网回归与 TUS1 基线（4320 passed / 44 skipped /
  1 xfailed）对比无新增失败，tee 到 `/tmp/spec-fleet/tus1/logs/TUS4.log`。
- 无用量路径：`QueryEvalResult.to_dict()` / `EvalReport.to_dict()` 与基线键集合逐键一致。

## Deviations

- `answer_generator.py` 对 `core.trace.token_usage` 改为**函数级延迟导入**（类型注解走
  `TYPE_CHECKING`）：`core.trace` 包 `__init__` 会连带加载 `observability.logger`，顶层
  导入会打破 `test_chat_layering` 的 core.chat 分层守卫；对齐 `engine.py:164-166` 同款
  守卫先例。首轮全量回归 1 failed（test_chat_layering）即此因，修复后全绿。
- 其余按计划执行。Fix-Rounds: 1（layering 修复；另有 1 例为本任务新写测试的算术勘误，
  见 TUS4 报告「预期变更的既有断言」节）。
