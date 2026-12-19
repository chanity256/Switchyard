# Plan: [OF3] 降级文件单列（CLI 汇总 + Web UI 任务结果）

Status: implemented

## Files

1. `src/ingestion/pipeline.py` — `IngestionResult` 增 `ocr_fallback: bool = False`（load 阶段后按 `ocr_details.fallback_used` 填写；skip 路径恒 False）+ `to_dict` 键。
2. `scripts/ingest.py` — `FileOutcome.ocr_fallback`（`from_result` 透传，`to_dict`）；`IngestSummary.degraded`（`aggregate` 按 success 且降级计数）+ `to_dict`；逐文件成功行降级时追加 ` ocr=fallback`；`render_summary` 仅 `degraded > 0` 时追加单列块。
3. `src/observability/dashboard/services/ingestion_service.py` — `IngestionSummary` 增 `degraded` / `degraded_files`（D6 只改后端，`__str__` 不变）；`ingest()` 按 `result.ocr_fallback` 计数。
4. `tests/unit/test_ingest_degraded_of3.py` — 新文件：`IngestionResult.to_dict` / FileOutcome 透传 / aggregate 计数 / render_summary 条件块与零降级逐字不变 / IngestionService 计数 / pipeline fallback 端到端（PdfLoader + FakeOcrBackend 注入失败页）。

## Order

pipeline → ingest.py → ingestion_service → tests。

## Risks

- `degraded == 0` 时 `render_summary` 文本必须与基线逐字相同（保护既有 `test_ingest_entry.py` / `test_ingest_source_filters.py` 断言，不修改）。
- `IngestionSummary.__str__` 不变（前端/旧文案契约）；新字段带默认值，`dataclasses.asdict` 透出自动生效。
- skip / failed 路径 `ocr_fallback` 恒 False。

## Verification

- 新文件用例全绿；`pytest tests/unit/test_ingest_entry.py tests/unit/test_ingest_source_filters.py tests/unit/test_ingestion_service.py tests/integration/test_ingestion_ocr.py tests/unit/test_ingestion_pipeline.py -q` 基线全绿。

## Deviations

（无）
