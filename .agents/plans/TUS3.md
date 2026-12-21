# Plan: [TUS3] 摄取侧补 token_usage 字段

Status: planned

按 `docs/specs/TOKEN_USAGE_STATS_SPEC.md` §3.2 / §3.3 / §4（TUS3 行）实现摄取侧四个调用点的 `token_usage` 补字段；TUS1 公共接口（`core.trace.token_usage.UsageAccumulator` / `normalize_usage`、`libs.embedding.EmbeddingResult` / `BaseEmbedding.embed_with_usage`）照 TUS1 报告使用，不改 TUS1 文件。只增键不改键；不发生调用不写 `token_usage`（D6）；不改请求行为。

## Files

1. `src/ingestion/transform/chunk_refiner.py` — `_llm_refine` 由 `chat_text` 改调 `chat()` 取 `.content`（单条 user 消息，与 `chat_text` 文本语义逐字等价）；`transform` 每次调用建一个 `UsageAccumulator`，`_refine_one` → `_llm_refine` 透传；details 追加 `token_usage`（`to_details()` 非 None 时）。
2. `src/ingestion/transform/metadata_enricher.py` — `_llm_enrich` 同样改调 `chat()`；`transform` 建累加器经 `_enrich_one` 透传；details 追加 `token_usage`。
3. `src/ingestion/transform/image_captioner.py` — `transform` 建两个累加器（总量 + 判型分量）传入 `_caption_one`；`_classify_image` / 描述调用两处 `chat_with_image` 返回值 `usage` 累加；details 追加 `token_usage`；type_aware 开启且有判型调用时追加 `classify_token_usage`。MRI3 去重 / OF2 跳过 / type_cache 命中均不产生调用，`calls` 即实际调用次数。
4. `src/ingestion/embedding/dense_encoder.py` — `embed()` 改调 `embed_with_usage(texts)`（取 `.vectors`），每次 `encode`（= 每批一次）一个累加器；details 追加 `token_usage`。`batch_processor.py` 预计零改动（每批一个阶段的现状不变）。
5. `tests/unit/test_chunk_refiner.py`、`tests/unit/test_metadata_enricher_contract.py`、`tests/unit/test_dense_encoder.py` — 末尾追加用例（不改既有断言）。
6. `tests/unit/test_image_captioner_token_usage.py` — 新建（不改既有 Captioner 测试）。

## Order

先写 plan → 逐模块实现（refiner → enricher → dense_encoder → captioner）→ 追加/新建测试 → 定向测试 → 全量禁网回归。

## Risks

- **既有调用契约**：`test_chunk_refiner.py` 以 `(self, text, trace)` 签名 monkeypatch `_refine_one`（规则模式）——累加器只在 `use_llm` 为真时以 `usage_acc=` 关键字传入，规则模式调用形态逐字不变。
- **失败调用语义**（§3.2）：异常 / 无响应不计入 `calls`（usage 累加放在拿到响应之后）；拿到响应但解析失败（JSON 不合法 / 判型不可解析）照常计入。Captioner `_classify_image` 内部吞异常回落 `other`，usage 累加点放在 `try` 之后、解析之前。
- **逐字节不变**：开关关闭 / LLM 或 Vision 不可用 / 无调用 → `to_details()` 为 None → 不写键；既有 details 键与顺序不变（新键追加在末尾）。
- **CTP 语义不回退**：判型 / 缓存 / 失败计数逻辑（R6 限定）不动，只在调用点旁追加累加；判型分量 `classify_token_usage` 仅在有实际判型调用时出现（D6 推论，无需额外开关判断）。

## Verification

- 追加/新建用例断言：开关关闭时 details 与基线逐字节一致；开启时 `calls` 等于实际调用次数（含 MRI3 去重、OF2 跳过、type_cache 命中）；type_aware 时 `classify_token_usage` 出现且为判型分量；摄取 transform 阶段数不变（R1）。
- 定向：`pytest tests/unit/test_chunk_refiner.py tests/unit/test_metadata_enricher_contract.py tests/unit/test_dense_encoder.py tests/unit/test_batch_processor.py tests/unit/test_image_captioner_*.py tests/unit/test_image_captioner_token_usage.py tests/unit/test_ingestion_pipeline.py tests/unit/test_token_usage.py`（禁网 CI 等价参数）全绿。
- 全量：CI 等价禁网 `pytest tests`，与 TUS1 基线（4320 passed / 44 skipped / 1 xfailed）对比无新增失败；`check_redlines.py` 0 违规。

## Deviations

- `dense_encoder.encode` 对 `embed_with_usage` 采用 `getattr` 探测 + 回退 `embed`（而非直接调用）：全量回归发现 `tests/unit/test_ingest_degraded_of3.py` 等处的 duck-type fake 只实现 `embed`、不继承 `BaseEmbedding`，直接调用会 `AttributeError`；该测试文件不在本任务允许清单内，故在实现侧兼容（对齐 OF1 `load_with_progress` 的 getattr 先例），fake 零改动，usage 记 None（D6 计数键）。
- D6 口径澄清：embedding 阶段每次 encode 必然发生一次调用，provider 未返回 usage 时按 D6 只写 `calls` / `calls_with_usage` 计数键（R7「调用了但无用量」可见）；「details 逐字节一致」仅适用于不发生调用的场景（use_llm 关闭 / Captioner 关闭 / Vision 不可用 / OCR 全跳过）。
