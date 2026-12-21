# Plan: [TUS-INT] TUS1–TUS5 并行集成的缺陷修复与端到端验证

Status: implemented

## Files

修改（按顺序）：

1. `src/core/trace/token_usage.py` — 缺陷 3：`UsageAccumulator.add` 对 Mapping 输入先经
   `normalize_usage` 归一（幂等；归一后 None 视为无 usage），别名形态不再丢 token，
   「有 usage 但无可识别键」不再错计 `calls_with_usage`。
2. `src/core/chat/engine.py` — 缺陷 2：`_route` 写 `mode_routing.token_usage` 改为
   UsageAccumulator 形态（复用既有 `_token_usage_details` 助手；仅后端返回 usage 时写；
   既有 `input_tokens` 键不变）。
3. `src/observability/dashboard/services/trace_service.py` — 缺陷 1：`stage_tokens`
   对每个阶段按「details 子字典优先、阶段顶层兜底」读取来源键；E4 去重预扫描同口径；
   `token_usage` 缺 `calls` 但有 token 键时按 `calls=1` 兜底（TUS2 中间形态兼容）；
   evaluation 的嵌套形态（`{"generation": ..., "judge": ...}`，TUS4 实际写法，TUS5
   并行开发时未知）并入同一行。
4. `tests/unit/test_token_usage.py` — 缺陷 3 用例（别名形态、幂等、无可识别键）。
5. `tests/unit/test_trace_token_summary.py` — 缺陷 1 用例（顶层形态：chat_generation /
   llm_stream / mode_routing / chat_history / chat_rewrite 的顶层键；agentic_search /
   tree_search 按 details 真实写法锁定；evaluation 嵌套形态；classify_token_usage 不重复计入）。
6. `tests/unit/test_query_token_usage.py` — 缺陷 2 预期变更：mode_routing 顶层
   `token_usage` 断言由归一 usage 字典改为 UsageAccumulator 形态（原 → 新见报告）。
7. `tests/integration/test_token_usage_end_to_end.py` — 端到端 ①②③④（新建）。

不修改：任何生产者的既有写法、docs/、frontend/、其他既有测试断言。

## Order

先修消费/工具侧（token_usage.py → trace_service.py），再修 engine.py 形态，然后补
单测，最后写端到端集成测试并跑全量。

## Risks

- `add()` 归一化后只累加三个归一键：原实现允许任意键累加，但 `to_details()` 只输出
  `_TOKEN_KEYS`，无外部可见差异；并发用例（TUS1）输入已是归一形态，幂等。
- `stage_tokens` 读顶层兜底：TUS5 既有用例全部经 `_stage()` 助手构造（键在 details），
  details 优先保证既有断言不变。
- engine.py `_route` 改动触发 `test_chat_layering` 分层守卫：`_token_usage_details`
  已是模块级函数（其内部局部导入 `UsageAccumulator`），`_route` 复用它，不新增模块级导入。
- mode_routing 形态变更影响消费方：`stage_tokens` 的 calls 兜底已覆盖新形态（calls=1）
  与 TUS2 中间形态（无 calls 有 token 键 → calls=1）。

## Verification

- 定向：`test_token_usage.py + test_trace_token_summary.py + test_query_token_usage.py +
  test_chat_engine.py + test_mode_router.py`（禁网 CI 等价参数）全绿。
- 端到端：`tests/integration/test_token_usage_end_to_end.py` ①②③④ 全绿。
- 全量：`NO_PROXY='*' pytest tests -o addopts="" -q --disable-socket --allow-unix-socket
  --allow-hosts=127.0.0.1,localhost,::1` 0 failed（基线 4347+4344 合集，以实测为准）。
- 红线：`python scripts/check_redlines.py` 0 违规。

## Deviations

1. **evaluation 嵌套形态并入读取（计划外核实发现）**：逐生产者核实时发现 TUS4 的
   `ragas_evaluator` 写的是 `details["token_usage"] = {"generation": ..., "judge": ...}`
   嵌套形态（TUS5 并行开发时未合入），`stage_tokens` 原口径（平铺读 `calls`）整段跳过。
   属缺陷 1 同类衔接缺陷，已按任务书「逐个生产者核实实际写法」的要求一并修复：
   `_token_usage_parts` 识别嵌套形态，两分量 calls 与 token 键分别求和并入同一行，
   子字典缺 `calls` 但有 token 键按 1 次调用兜底。
2. **mode_routing 形态修复复用既有 `_token_usage_details` 助手**（engine.py 模块级
   函数，内部已局部导入 `UsageAccumulator`），而非内联新建累加器——避免重复代码，
   且不新增模块级导入（`test_chat_layering` 分层守卫保持绿）。
3. **新建 e2e 测试文件在 Test 步内修正自身笔误**：`tests/integration/
   test_token_usage_end_to_end.py` 创建于 fix_mode 标记之后，`test_guard` 将其视为
   既有测试拒绝修改。按协议移除标记（退出 Test 步）→ 修正新建文件 → 重建标记
   （重新进入 Test 步），共 4 轮；修正内容均为新测试自身的构造错误（fake 未实现
   抽象方法、期望行序/method 值与真实引擎不符、直接形态与 API 序列化形态混淆），
   未触碰任何既有测试与断言，未以删标记绕过对既有测试的拒绝。
4. **真实行序修正预期**：真实 ChatEngine 一轮的阶段顺序为 chat_history →
   chat_rewrite → mode_routing → dense_retrieval → chat_generation，e2e 断言按实测
   顺序书写（首次出现的行序）。
