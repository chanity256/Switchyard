# Plan: [TUS2] 查询侧补字段（dense_retrieval / chat_history / chat_rewrite / rerank / mode_routing）

Status: implemented

任务规格：docs/specs/TOKEN_USAGE_STATS_SPEC.md §3.2 / §3.3 / §4（TUS2）；TUS1 公共接口按
/tmp/spec-fleet/tus1/reports/TUS1.md 使用（normalize_usage / UsageAccumulator /
EmbeddingResult / BaseEmbedding.embed_with_usage）。

## Files

修改（src）：

1. `src/core/query_engine/dense_retriever.py` — `embed([query])` 改调
   `embed_with_usage([query])`（取 `.vectors`，向量语义不变）；`dense_retrieval`
   details 追加 `token_usage`（UsageAccumulator；单次调用，`calls=1`）。
2. `src/core/chat/context.py` — `ContextProcessor._ask` 改为返回 `ChatResponse`；
   `FilterOutcome` / `RewriteOutcome` 增可选字段 `usage`（归一后 TokenUsage）与
   `responded`（拿到响应才 True）。
3. `src/core/chat/engine.py` — 过滤用量写 `chat_history.token_usage`、改写用量写
   `chat_rewrite.token_usage`（responded 才计数，异常路径不计数 = §3.2「失败的调用
   不计入 calls」）；`_route` 读 `router.last_usage` 写 `mode_routing.token_usage`
   （仅后端返回 usage 时；`input_tokens` 既有键不变）。
4. `src/libs/mode_router/base_mode_router.py` — `BaseModeRouter` 增 `last_usage`
   （经 normalize_usage 归一），与 `last_input_tokens` 在 `decide()` 同时机重置。
5. `src/libs/mode_router/system_one_router.py` — `_answers` 解析响应 usage 全部键：
   `self.last_usage = normalize_usage(usage)`；`last_input_tokens` 赋值时机与语义不变。
6. `src/libs/reranker/llm_reranker.py` — `chat_text(prompt, trace=...)` 改调
   `chat([ChatMessage("user", prompt)], trace=...)`（与 `BaseLLM.chat_text` 逐字等价的
   消息构造，文本语义不变），按 `last_fallback` 先例存 `last_token_usage`（归一；
   rerank 开始时重置，chat 成功返回后赋值，异常保持 None）。
7. `src/core/query_engine/reranker.py` — 成功路径读取
   `backend.last_token_usage`（仅 `hasattr` 的 LLM 后端），经 UsageAccumulator 写
   `rerank.details.token_usage`；空候选路径与 `_fallback`（调用失败）不写。

修改（tests）：`tests/unit/test_dense_retriever.py`、`test_chat_context.py`、
`test_chat_engine.py`、`test_llm_reranker.py`、`test_mode_router.py` 各追加用例；
新建 `tests/unit/test_query_token_usage.py`（跨模块编排层用例 + 无 usage 基线对照）。

新建：本计划文件 `.agents/plans/TUS2.md`。

## Order

先 libs 层（mode_router、llm_reranker，自底向上），再 core 调用方（dense_retriever、
context、engine、query_engine/reranker），最后测试。TUS1 文件零改动。

## 关键裁决与理由

- **D6 形态**：调用了但 provider 未返回 usage 时，`token_usage` 写
  `{"calls": N, "calls_with_usage": 0}`（§3.2 契约 + R7「调用了但无用量」可见性）；
  既有 details 键与顺序逐字节不变，新键只追加在末尾。阶段内没有调用（过滤关闭 /
  空历史 / 空候选 / mode_routing 后端未返回 usage）时不写 `token_usage`。
- **FilterOutcome/RewriteOutcome 增 `responded` 字段**（任务要求之外的最小补充）：
  「LLM 异常（不计入 calls）」与「拿到响应但无 usage（计入，calls-only）」在
  `usage=None` 时无法区分，必须有布尔位；否则 D6 的失败语义不可实现。Python 侧
  dataclass 字段，不影响任何 trace 契约。
- **mode_routing 特例**：按任务/§3.3 明示「仅后端返回 usage 时」写
  `token_usage = dict(router.last_usage)`（归一形态，无 calls 键）；无 usage 时既不写
  token_usage 也不改 `input_tokens`。
- **rerank 只认 LLM 后端**：`hasattr(backend, "last_token_usage")` 判定，cross-encoder
  等非 LLM 精排不写（D10/G1 边界）。

## Risks

- 既有 details 键序 / 值被扰动 → 新键一律 `dict` 末尾追加；无 usage 时既有键逐字节一致
  （新测试用全字典对照锁定）。
- `chat_text` → `chat()` 文本语义漂移 → 已核对 `BaseLLM.chat_text`：构造
  `[ChatMessage("user", text)]` 后委托 `chat()`，改写后消息序列与 kwargs 透传完全一致。
- 共享实例并发串线（router/reranker 的 last_* 状态）→ 与既有 `last_input_tokens` /
  `last_fallback` 同级风险（规格 R3 已接受），不改请求行为。
- 既有测试断言 → 已核查五个测试文件对相关阶段均为子集断言，无全字典相等断言。

## Verification

- 定向：`NO_PROXY='*' <venv> -m pytest tests/unit/test_dense_retriever.py
  tests/unit/test_chat_context.py tests/unit/test_chat_engine.py
  tests/unit/test_llm_reranker.py tests/unit/test_mode_router.py
  tests/unit/test_query_token_usage.py tests/unit/test_token_usage.py -q --disable-socket
  --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1`
- 全量禁网回归（CI 等价）tee 到 /tmp/spec-fleet/tus1/logs/TUS2.log，对照 TUS1 基线
  4320 passed / 44 skipped / 1 xfailed，0 failed。
- `python scripts/check_redlines.py` 0 违规。

## Deviations

- 无计划外文件改动。（如实现中触发，回填于此。）
