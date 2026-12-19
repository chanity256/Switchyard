# Plan: [OF4] `--retry-degraded` 补跑降级文件

Status: implemented

## Files

1. `src/libs/ocr/base_ocr.py` — 非抽象 `probe_ready() -> bool`，默认 True。
2. `src/libs/ocr/http_backend.py` — 覆写：带 Bearer `GET /api/v1/status`，200 且 `ready is True` 才 True；连接失败 / 401 / 非 200 / 非 JSON / `ready: false` 一律 False 不抛。
3. `src/libs/ocr/fake_backend.py` — 构造参数 `ready: bool = True`，`probe_ready` 返回之。
4. `scripts/ingest.py` — `--retry-degraded`（互斥组）；`select_degraded_records`（success + `parser_version=="PdfLoader+ocr_fallback"`，`--path` 限定同 `select_failed_records` 语义）；`_probe_ocr_ready`（OcrFactory 构造后端探测，异常按未就绪）；`_main_retry_degraded`（OCR 未启用 EXIT_USAGE → 未就绪 EXIT_FAILURE 零重摄取 → 选记录 → 缺文件 warn 跳过 → `run_ingest(force=True)`）；`parse_args` 允许 `--path` 省略；`main` 分发。
5. `tests/unit/test_ingest_retry_degraded.py` — 新文件：互斥 / `--path` 可省 / OCR 关闭拒绝 / 未就绪零重摄取非零退出 / 只选降级记录 / `--path` 限定 / 缺文件跳过 / 补跑后选不到 / 强制 force / `probe_ready` MockTransport 四态。

## Order

base → http/fake 后端 → ingest.py → tests。

## Risks

- 就绪探测先于存储构建：未就绪时零 `pipeline.run`、零 embedding（D5，不自动绕过 `should_skip`）。
- `run_ingest(force=True)`：补跑必须绕过 SHA256 增量跳过（降级记录哈希未变）。
- 补跑后 `mark_success` 覆盖 `parser_version`（`+ocr` 或仍降级 `+ocr_fallback`）→ 再次运行幂等。
- 红线：仅经 `libs.ocr` 抽象 / 工厂，永不 `import paddleocr`（`check_redlines` 白名单不变）。

## Verification

- 新文件用例全绿；`pytest tests/unit/test_ingest_entry.py tests/unit/test_ingestion_retry.py tests/unit/test_ocr_http_backend.py tests/unit/test_ocr_config.py -q` 基线全绿；`python scripts/check_redlines.py` 0 违规。

## Deviations

（无）
