# Plan: [TUS1] 用量归一与取值路径

Status: implemented

规格依据：`docs/specs/TOKEN_USAGE_STATS_SPEC.md` §3.2 / §3.3 / §4（D1、D6 已裁决）；Ollama 非流式 `chat()` 解析 usage 为 G3。

## Files

按改动顺序：

1. `src/core/trace/token_usage.py`（新建）——`TokenUsage`（TypedDict, total=False）、`normalize_usage`、`UsageAccumulator`，零新依赖，模块与公开函数写清 D1 / D6 语义。
2. `src/libs/embedding/base_embedding.py`——新增 `EmbeddingResult`（`vectors` + `usage` 轻量 dataclass）与非抽象方法 `embed_with_usage(texts, *, trace=None, **kwargs)`，缺省实现调 `embed()` 返回 `usage=None`。
3. `src/libs/embedding/openai_embedding.py`——`embed_with_usage` 覆盖：请求/解析逻辑原样搬入，响应 `usage` 经 `normalize_usage` 归一；`embed()` 改为委托它取 `vectors`（含既有 `EmbeddingRequestError` 重包装语义）。
4. `src/libs/embedding/ollama_embedding.py`——同口径覆盖；usage 优先读响应 `usage` 子字典，否则取顶层 `prompt_eval_count` / `eval_count`；`embed()` 委托。
5. `src/libs/embedding/__init__.py`——导出 `EmbeddingResult`（供第 2 波调用方导入）。
6. `src/libs/llm/ollama_llm.py`——抽 `prompt_eval_count`/`eval_count` → usage 的小助手（两者均为 int 才填充，与流式路径逐字同口径），`_parse_response` 与 `_parse_ndjson` 共用；非流式 `ChatResponse.usage` 不再写死 `None`。
7. `tests/unit/test_token_usage.py`（新建）——§4 TUS1 全部要点。
8. 追加用例：`tests/unit/test_ollama_llm.py`（非流式 usage）、`tests/unit/test_ollama_embedding.py`、`tests/unit/test_embedding_providers_smoke.py`（`embed_with_usage`，httpx/transport 注入带 usage 响应）；fake 缺省实现用例放 `test_token_usage.py`。

## Order

先立 `token_usage.py`（其余全部依赖它）→ 抽象层（EmbeddingResult + 缺省实现）→ 两个真实 provider 覆盖 → 导出 → Ollama LLM 非流式 → 测试 → 定向 pytest → 红线检查 → 全量禁网回归。

## Risks

- **`embed()` 返回值契约回归**：全部既有调用方（`dense_retriever` / `dense_encoder` / `ragas_adapters` / `batch_processor`）依赖 `embed() -> list[list[float]]`。对策：`embed()` 一律 `return self.embed_with_usage(...).vectors`，请求构建、错误语义逐字不变。
- **流式 `last_usage` 语义回归**：`_parse_ndjson` 的 usage 分支改为与 `_parse_response` 共用同一 helper，条件逐字等价（两者均为 int 才填充）。
- **既有测试语义**：已 grep 核实 `test_ollama_llm.py` 无任何 `usage` 断言（无「预期变更」）；`test_ollama_stream.py` 流式断言不动；`test_llm_providers_smoke.py` 只覆盖 OpenAI chat，不触及本次改动。
- **请求行为不变**：不增删请求参数、不改重试 / 降级 / 失败语义；`normalize_usage` 对非法值只丢弃不抛错。
- **改 `azure_embedding.py`**：`AzureEmbedding` 继承 `OpenAICompatibleEmbedding`，自动获得 `embed_with_usage`，无需改动；用例在 smoke 测试中锁定。

## Verification

- 定向（禁网 CI 等价参数）：`tests/unit/test_token_usage.py`、`test_ollama_llm.py`、`test_ollama_embedding.py`、`test_embedding_providers_smoke.py`、`test_llm_providers_smoke.py` 全绿。
- 全量：`NO_PROXY='*' pytest tests -q --disable-socket ...` | tee `/tmp/spec-fleet/tus1/logs/TUS1.log`，基线 3803 passed / 38 skipped / 1 xfailed 量级加新增用例数。
- 红线：`python scripts/check_redlines.py` 0 违规。

## Deviations

（实现如偏离本计划，在此回填。）
