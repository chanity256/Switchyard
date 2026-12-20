# Plan: [OF2] Captioner 跳过 OCR 回填页图片

Status: implemented

## Files

1. `src/core/settings.py` — `ImageCaptionerConfig` 增 `skip_ocr_pages: bool = True`（D4）；解析白名单 `ic_known` 加入，非 bool 值 fail-fast（对齐 `skip_blank_pages` 风格）。
2. `src/ingestion/transform/image_captioner.py` — `_caption_one` 在调 Vision 前按页跳过（`ref["page"] + 1 ∈ metadata.ocr_pages`，D3）；返回元组扩为 5 元（增 `skipped_ocr`）；`transform` trace 增 `images_skipped_ocr`；模块 docstring 补 OF2 契约。
3. `tests/unit/test_image_captioner_ocr_skip.py` — 新文件：命中页零 Vision 调用 / 计数 / 无降级标记；开关关闭与 `ocr_pages` 缺失行为不变；降级页图片照常描述。（R-ORF4-01 勘误：其中「配置默认值 / 非 bool fail-fast / 未知键白名单」4 个配置用例的实际落点为 `tests/unit/test_ingestion_config.py`——ORF4 按 D1 方案 A 迁出，断言未变；本文件只保留 Captioner 行为用例。）

## Order

settings → captioner → tests。配置键先行（captioner 读取新键），测试与实现同提交。

## Risks

- `ocr_pages` 为 1-based（D8），`ImageRef.page` 为 0-based → 判定 `page + 1 in ocr_pages`。
- 被跳过图片：占位符保留、ImageStorage 登记保留、不计失败、不置 `has_unprocessed_images`。
- `ocr_pages` 缺失 / `skip_ocr_pages=false` / OCR 未开 → 行为与基线逐字节相同（既有 Captioner 测试不修改）。
- MRI3 内容哈希去重不受影响（跳过判定在去重之前，跳过不写缓存）。

## Verification

- 新文件用例全绿；`pytest tests/unit/test_image_captioner_*.py tests/unit/test_ingestion_config.py tests/unit/test_ingestion_pipeline.py -q` 全绿（基线不变）。

## Deviations

（无）
