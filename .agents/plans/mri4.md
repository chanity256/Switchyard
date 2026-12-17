# Plan: MRI4 — 图片描述注入正文（MARKDOWN_REMOTE_IMAGE_SPEC §3.5）

任务来源：`docs/specs/MARKDOWN_REMOTE_IMAGE_SPEC.md` §5 MRI4（D3 已由用户确认，2026-12-16）。
目标：Captioner 把描述写进 chunk 正文，兑现 DEV_SPEC C7 契约（正文含 `[图片描述: ...]`，可被 dense + BM25 检索）。

## 设计要点（严格按规格 §3.5 方案 A）

- 注入发生在 **split 之后**（Captioner transform 内），不破坏占位符原子性；chunker 不改。
- 格式：`[IMAGE: {id}]` → `[IMAGE: {id}]\n[图片描述: {caption}]`（仅对本次成功生成 caption 的 image_id）。
- `image_refs` / `images` / `image_captions` metadata 保持不变；chunk `start_offset` / `end_offset` 保持注入前语义（文档级近似，规格明示）。
- `max_caption_chars`（默认 500）截断加省略号 `…`。
- `inject_into_text: false` 或 Captioner 关闭/降级（无 captions）时正文与基线逐字节一致。
- 注入生效（`enabled && inject_into_text`，配置层面）时 `chunk_version` auto 值追加 `/caption=inject`。

## 文件变更清单（按顺序）

1. `src/core/settings.py`
   - `ImageCaptionerConfig` 增字段：`inject_into_text: bool = True`、`max_caption_chars: int = 500`；docstring 补 MRI4 语义。
   - `_build_ingestion` 的 `image_captioner` 解析：读两个新键；`max_caption_chars` 须为正 int（bool 除外），非法 fail-fast `ConfigError`；known keys 集合加 `inject_into_text` / `max_caption_chars`（未知键报错走既有 `_extra`）。
   - `resolve_ingestion_versions`：`chunk_version == auto` 且 `image_captioner.enabled && inject_into_text` 时 auto 值追加 `/caption=inject`。
   - `IngestionVersionPolicyConfig` docstring 的 chunk_version 推导口径补一句。
2. `src/ingestion/transform/image_captioner.py`
   - `__init__` 读 `inject_into_text` / `max_caption_chars`。
   - `_caption_one`：captions 生成后，若 `inject_into_text` 且 captions 非空，对 chunk.text 逐 image_id 把 `[IMAGE: {id}]` 替换为 `[IMAGE: {id}]\n[图片描述: {截断后 caption}]`，返回新 Chunk（新 text）；caption 截断在注入处做（metadata 里存原文，正文存截断稿——metadata 契约不变）。
   - 模块 docstring 补注入说明。
3. `config/settings.yaml`
   - `ingestion.image_captioner` 节补两行注释性默认值（`inject_into_text: true` / `max_caption_chars: 500`），`enabled` 保持 `false`（基线行为不变）。
4. 新测试 `tests/unit/test_image_captioner_inject.py`（复用 `test_image_captioner_fallback.py` 的 `_MockVisionLLM` / `_image_chunk` 手法）：
   - 启用 + 注入：正文含 `[IMAGE: img_x]\n[图片描述: ...]`；metadata `image_captions` / `image_refs` / `images` 不变；offsets 保留。
   - `max_caption_chars` 截断（含省略号）；正文用截断稿、metadata 存原文。
   - `inject_into_text: false`：text 逐字节等于原 chunk（metadata 仍写 captions）。
   - Captioner 关闭：text 不变（既有 fallback 测试已锁，显式再断言一次 text）。
   - 部分失败：仅成功图注入，失败图占位符原样。
   - 同 chunk 多图：各占位符各注入各的描述。
   - PDF 形态 chunk（doc_type=pdf、page 字段 ImageRef）：同样注入（跨格式生效证据）。
   - trace 打点不变（images_captioned 计数不受注入影响）。
5. `tests/unit/test_ingestion_config.py` 增补：
   - 新键默认值 / 显式解析；`max_caption_chars` 非法值 fail-fast；`image_captioner` 未知键报 `ConfigError`。
   - `resolve_ingestion_versions`：enabled+inject → `.../refine=rule/caption=inject`；仅 enabled、inject=false → 无追加；关闭 → 无追加；显式 chunk_version 覆盖不受影响。

## 既有测试语义（不得破坏）

- `tests/unit/test_image_captioner_fallback.py` 全部 15 例（尤其 `test_chunk_contract_preserved` 用默认关闭配置断言 text 不变——注入仅在 enabled+成功时发生，不受影响）。
- `tests/unit/test_ingestion_pipeline.py:330`（Captioner 关闭时 `image_captions` 不在 metadata）。
- `tests/unit/test_ingestion_config.py` 既有 `chunk_version` 断言（默认关闭 → 不追加）。

## 红线自查

- 零网络：测试全用注入 fake Vision LLM；无新依赖；不改 `ImageRef` 契约；不动 OCR/sirchmunk；stdout 纪律不涉及。

## 正确性证明

- 新增单测全绿 + `pytest tests/unit/test_image_captioner_fallback.py tests/unit/test_ingestion_config.py tests/unit/test_ingestion_pipeline.py -q` 全绿；收口前跑 `NO_PROXY='*' pytest tests -q --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost,::1` 全量与 `check_redlines.py`。
