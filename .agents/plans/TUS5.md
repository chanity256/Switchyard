# Plan: [TUS5] 服务端 token 汇总（TraceService.stage_tokens + TokenSummary + 详情路由）

Status: implemented

规格依据：`docs/specs/TOKEN_USAGE_STATS_SPEC.md` §3.4 / §4（D2 / D3 / D6 / E4 已裁决）；TUS1 已交付 `core.trace.token_usage`（normalize_usage / TokenUsage）。28 号 D2 口径：详情在截取前 200 个 stage 之前基于完整记录计算。

## Files

按改动顺序：

1. `src/observability/dashboard/services/trace_service.py` —— 新增 `stage_tokens(record) -> dict | None`（只读完整记录，按 §3.4 来源映射表实现；同阶段 + 同 method + 同类别合并一行，行序按首次出现；totals 按类别小计；无行返回 None）。导入 TUS1 的 `normalize_usage`（服务层可以依赖 core 层，方向自上而下合法）。
2. `src/api/schemas/traces.py` —— 新增 `TokenSummaryRow`（stage / method / category / calls / prompt_tokens / completion_tokens / total_tokens，token 键可空缺省 None）与 `TokenSummary`（rows / totals）；`TraceDetail` 增 `token_summary: TokenSummary | None = None`。`__all__` 同步。
3. `src/api/routes/traces.py` —— 详情接口在 `stages[:200]` 截取之前调 `stage_tokens(record)` 计算 token_summary（与 timings 同口径），传入 TraceDetail；列表 API 不变。
4. `tests/unit/test_trace_token_summary.py`（新建）—— 来源映射全表、llm_stream 去重、历史形态（只有 input_tokens / 只有 sidecar 字段 / 只有 chat_generation.usage）、无行返回 None、method 分组与行顺序、合并与 totals 口径。
5. `tests/integration/test_trace_detail_bounds.py`（追加用例，不改既有断言）—— 超过 200 个 stage 时 token_summary 与完整记录计算结果一致（token 阶段分布在截断窗口之外也计入）。
6. `tests/integration/test_api_traces.py`（追加用例，不改既有断言）—— 详情响应含 token_summary；无 token 数据时为 null；列表 API 响应不含 token_summary。

`src/api/schemas/__init__.py` 仅含 docstring、无导出清单，无需改动。

## 行为裁定（规格未逐字覆盖处，随实现落地并在报告说明）

- **行产生条件**：来源映射表中「读到的键」全部缺失 / 非法的 stage 不产生行（保持「没有任何行返回 None」的口径；`chat_generation` 无 usage、`mode_routing` 无 token_usage 也无 input_tokens、sidecar 无 `llm_call_count` 时均跳过）。而 `token_usage` 字典存在但 `calls_with_usage == 0`（调用了但 provider 全程未回 usage，D6）时**照常出行**，`calls` 取字典 `calls`，token 键缺省——「调用了但无用量」在汇总中可见。
- **`mode_routing` 回退**：无 `token_usage` 时读 `input_tokens`（历史 system-one 形态），经 `normalize_usage({"input_tokens": N})` 归一为 `prompt_tokens`，`calls` 记 1；两者都无则跳过。
- **sidecar 行**：`llm_call_count`（合法 int 且 >0）为行存在条件；`total_llm_tokens` 合法 int 时累加；不派生 prompt / completion。
- **token 键取值**：`token_usage` 字典中的 prompt / completion / total 三键直接读（已是归一形态）；`chat_generation` / `llm_stream` 的 `usage` 先经 `normalize_usage` 归一（含 total 缺失求和）。合并不做二次派生。
- **rows 的 token 键可空性**：schema 中 prompt / completion / total 为 `int | None = None`（缺失序列化为 null），method 同为 `str | None`——§3.4 示例 JSON 中无 sidecar 行，null 是「该类别没有此分量」的自然表达（§3.5 前端对 sidecar 列显示 `-`）。
- **totals**：`dict[category, dict]`，`calls` 恒在；token 键只在该类别实际累加到时出现（对齐 D6「只出累加到的键」）。

## Order

先 service（schema 与路由都依赖其输出形态）→ schema → 路由 → 单测 → 集成追加 → 定向 pytest → 红线 → 全量禁网回归（tee）→ 报告。

## Risks

- **既有测试语义（28 号）**：`test_trace_detail_bounds.py` / `test_api_traces.py` 既有断言不动；详情响应新增 `token_summary` 键（无 token 数据为 null），既有断言均按键取值，不比对整个 body，无预期变更。
- **只增不改**：不改动任何既有阶段名与 details 键；`stage_timings` 等既有方法不动；列表 API 响应模型不变。
- **E4 双计**：llm_stream 在 trace 内存在带 usage 的 chat_generation 时整段跳过（预扫描标记，与 stage 顺序无关）。
- **服务层依赖方向**：`observability.dashboard.services` → `core.trace.token_usage` 合法（同 core 既有依赖）；服务层不 import api schemas，输出为 plain dict。
- **请求行为不变**：本任务纯读取侧，不改任何请求参数 / 重试 / 降级语义。

## Verification

- 定向（禁网 CI 等价参数）：`tests/unit/test_trace_token_summary.py`、`tests/integration/test_trace_detail_bounds.py`、`tests/integration/test_api_traces.py` 全绿。
- 全量：CI 等价禁网 `pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1` | tee `/tmp/spec-fleet/tus1/logs/TUS5.log`；基线以 TUS1 报告全量汇总行（4320 passed / 44 skipped / 1 xfailed）+ 本任务新增用例数为准。
- 红线：`python scripts/check_redlines.py` 0 违规。
- 报告附真实 `GET /traces/{id}` 响应中 token_summary 的 JSON 示例（取自测试），供 TUS6 对齐。

## Deviations

- Sync Spec 步骤未运行 `sync_spec.py`：该脚本会写 `.factory/skills/auto-builder/references/` 生成文件，超出本任务允许的文件清单（硬纪律「只改本任务文件」）；改为直接 Read 规格原文，输入等价。
