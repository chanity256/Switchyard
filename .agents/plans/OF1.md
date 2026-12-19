# Plan: [OF1] OCR 分批进度上报

Status: implemented

## Files

1. `src/libs/ocr/base_ocr.py` — `BaseOcrBackend.ocr_pdf_pages` 抽象签名追加可选关键字 `on_progress: Callable[[int, int], None] | None = None`（语义 `(已处理页数, 本次请求总页数)`）。
2. `src/libs/ocr/http_backend.py` — `PaddleOcrHttpBackend.ocr_pdf_pages` 每批结束（现有 `logger.info` 处）回调一次；`stopped` 分支的剩余页同样计入并回调；回调异常吞掉记 debug。零页请求不回调。
3. `src/libs/ocr/fake_backend.py` — `FakeOcrBackend.ocr_pdf_pages` 按页回调一次（成功/失败页都计），供离线断言序列。
4. `src/libs/loader/base_loader.py` — 新增非抽象 `load_with_progress(path, *, on_progress=None) -> Document`，默认实现直接 `return self.load(path)`。
5. `src/libs/loader/pdf_loader.py` — 抽出 `_load(path, ocr_progress)` 共享实现；`load` 调 `_load(path, None)` 行为不变；覆写 `load_with_progress` 把 `(done, total)` 页级回调透传到 `_apply_ocr_backfill` → `ocr_pdf_pages`（仅回调非空时传关键字，兼容旧签名子类）。
6. `src/ingestion/pipeline.py` — load 阶段 `getattr(loader, "load_with_progress", None)` 探测；管线侧把页级回调包成 `_emit_progress(on_progress, STAGE_LOAD, done, total)` 复用既有异常隔离；不存在该方法时退回 `loader.load(source)`。
7. 测试：`tests/unit/test_ocr_http_backend.py`、`tests/unit/test_pdf_loader_ocr.py`、`tests/unit/test_ingestion_pipeline.py` 追加用例。

## Order

1 → 2/3（后端回调）→ 4/5（loader）→ 6（管线接线）→ 7（测试）。基类先行，实现随后，管线最后接线，测试与实现同提交。

## Risks

- 旧签名 `ocr_pdf_pages` 子类（测试自定义后端）：只在回调非空时才传 `on_progress` 关键字 → 无 TypeError。
- OCR 关闭 / 零页触发：不发任何额外事件，`load 1/1` 照旧 → 既有进度序列断言（`test_ingestion_pipeline.py:613` 等）不变。
- 回调异常不得阻断摄取：后端侧 try/except 吞掉记 debug；管线侧经 `_emit_progress` 隔离。
- 阶段名沿用 `load`（D2 已裁决），不新增阶段名。

## Verification

- `pytest tests/unit/test_ocr_http_backend.py tests/unit/test_pdf_loader_ocr.py tests/unit/test_ingestion_pipeline.py tests/integration/test_ingestion_ocr.py -q` 全绿（基线 24+21+17+5）。
- 新增用例：多批每批一次回调且末次 `done == total`；全局不可用后剩余页一次补齐到 total；`load_with_progress` 每页回调；OCR 触发时管线序列为若干 `load k/n` 后跟 `load 1/1`；回调抛异常不影响摄取。

## Deviations

（无）
