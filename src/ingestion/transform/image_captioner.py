"""ImageCaptioner：图片描述生成（阶段 C7）。

对含 ``metadata["image_refs"]`` 的 chunk 逐图生成 caption：

- **启用模式**（``ingestion.image_captioner.enabled=true``）：经 Vision LLM
  （``BaseVisionLLM.chat_with_image``）生成中文描述，写入
  ``metadata["image_captions"][image_id]``。prompt 取
  ``config/prompts/image_captioning.txt``（``{image_context}`` 为图片所在
  chunk 的上下文文本，截断防超长）。
- **降级模式**（默认禁用 / Vision 工厂创建失败 / 单图读取或调用异常）：
  保留 ``image_refs`` 与 ``images`` 原样，标记
  ``metadata["has_unprocessed_images"]=True``，不阻塞 ingestion。

标记约定：全部图片成功 → 移除 ``has_unprocessed_images`` 且不设置；
任一图片失败 → 置 True。无图片的 chunk 原样透传。

**描述注入正文**（MRI4，MARKDOWN_REMOTE_IMAGE_SPEC §3.5，DEV_SPEC C7 契约）：
``ingestion.image_captioner.inject_into_text``（默认 true）且启用时，成功
生成的 caption 追加到 chunk 正文对应占位符之后
（``[IMAGE: {id}]\\n[图片描述: {caption}]``），使 dense 与 BM25 可检索描述
内容。注入发生在 split 之后，不破坏占位符原子性；``image_refs`` /
``images`` / ``image_captions`` metadata 保持不变；``max_caption_chars``
限制注入正文中的描述长度（超出截断加省略号，metadata 存原文）。
``inject_into_text: false`` 或未产出 caption 时正文与基线逐字节一致。

**同内容去重**（MRI3，MARKDOWN_REMOTE_IMAGE_SPEC §3.4）：同一次
``transform`` 调用内按图片字节内容哈希复用已生成描述，相同内容的图片只调
一次 Vision；每个 image_id 仍各自写入 metadata 与正文注入（位置语义不变）。
跨文档不复用（上下文差异，规格 §2.2）。

**OCR 回填页跳过**（OF2，OCR_FOLLOWUPS_SPEC §3.3，D3/D4）：``ingestion
.image_captioner.skip_ocr_pages``（默认 true）且启用时，位于 OCR 已回填页
（chunk ``metadata["ocr_pages"]``，1-based）上的图片不再调用 Vision——OCR
已为该页补全文字，整页扫描图无需再描述（省 token 且避免内容重复）。被跳过
的图片不计失败、不置 ``has_unprocessed_images``，``[IMAGE: id]`` 占位符与
ImageStorage 登记保持不变；trace transform 子字典记 ``images_skipped_ocr``。
``ocr_pages`` 缺失（OCR 未开 / 未触发 / 全部降级）时行为与基线完全相同；
OCR 降级页不在 ``ocr_pages`` 中，其图片照常交给 Vision 作为文字缺失补充。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Sequence

from core.settings import Settings
from core.trace.trace_context import TraceContext
from core.types import Chunk
from ingestion.transform.base_transform import BaseTransform
from libs.llm import BaseVisionLLM, LLMFactory
from observability.logger import get_logger

__all__ = ["ImageCaptioner"]

#: 内置 prompt 兜底（prompt 文件缺失/为空时使用，保证不阻塞）。
_DEFAULT_PROMPT = """你是一位专业的图像理解助手。请根据给定的图片及其在文档中的上下文，生成一段准确、简洁且可被检索的中文描述。

上下文：
{image_context}

请描述图片中的关键信息，包括图片类型、关键对象、以及与上下文相关的结论。"""

#: 传给 Vision LLM 的上下文文本上限（字符）。
_CONTEXT_MAX_CHARS = 800


class ImageCaptioner(BaseTransform):
    """Vision LLM 图片 caption 生成器（禁用/失败降级，不阻塞 ingestion）。"""

    name = "image_captioner"

    def __init__(
        self,
        settings: Settings,
        vision_llm: BaseVisionLLM | None = None,
        *,
        prompt: str | None = None,
    ) -> None:
        self._enabled = settings.ingestion.image_captioner.enabled
        self._inject_into_text = settings.ingestion.image_captioner.inject_into_text
        self._max_caption_chars = settings.ingestion.image_captioner.max_caption_chars
        self._skip_ocr_pages = settings.ingestion.image_captioner.skip_ocr_pages
        self._logger = get_logger("switchyard.ingestion.image_captioner")
        self._vision_llm: BaseVisionLLM | None = vision_llm
        self._llm_unavailable_reason: str | None = None
        self._prompt = prompt if prompt is not None else self._load_prompt(
            settings.ingestion.image_captioner.prompt_path
        )
        if self._enabled and vision_llm is None:
            try:
                self._vision_llm = LLMFactory.create_vision_llm(settings)
            except Exception as exc:
                self._logger.warning("Vision LLM creation failed, degrade to markers: %s", exc)
                self._vision_llm = None
                self._llm_unavailable_reason = f"vision_llm_init_failed: {exc}"

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _load_prompt(self, prompt_path: str) -> str:
        """读取 prompt 模板；失败时用内置兜底（保证可用性优先于可配置性）。"""
        try:
            content = Path(prompt_path).read_text(encoding="utf-8")
        except OSError as exc:
            self._logger.warning("prompt file unreadable (%s), use builtin default", exc)
            return _DEFAULT_PROMPT
        content = content.strip()
        return content or _DEFAULT_PROMPT

    # ------------------------------------------------------------------
    # 对外接口
    # ------------------------------------------------------------------

    def transform(
        self,
        chunks: Sequence[Chunk],
        trace: TraceContext | None = None,
    ) -> list[Chunk]:
        out: list[Chunk] = []
        captioned = 0
        degraded = 0
        deduped = 0
        skipped_ocr = 0
        # MRI3：同一次 transform 内按图片字节内容哈希复用描述，同内容只调
        # 一次 Vision（跨文档不复用——上下文差异，规格 §2.2）。
        caption_cache: dict[str, str] = {}
        for chunk in chunks:
            image_refs = chunk.metadata.get("image_refs")
            if not image_refs:
                out.append(chunk)
                continue
            try:
                new_chunk, ok_count, fail_count, dedup_count, skip_count = self._caption_one(
                    chunk, caption_cache
                )
            except Exception as exc:
                self._logger.warning("chunk %s caption failed, keep original: %s", chunk.id, exc)
                metadata = dict(chunk.metadata)
                metadata["has_unprocessed_images"] = True
                degraded += 1
                out.append(
                    Chunk(
                        id=chunk.id,
                        text=chunk.text,
                        metadata=metadata,
                        start_offset=chunk.start_offset,
                        end_offset=chunk.end_offset,
                        source_ref=chunk.source_ref,
                    )
                )
                continue
            captioned += ok_count
            degraded += fail_count
            deduped += dedup_count
            skipped_ocr += skip_count
            out.append(new_chunk)
        if trace is not None:
            trace.record_stage(
                "transform",
                method=self.name,
                details={
                    "chunks_in": len(chunks),
                    "chunks_out": len(out),
                    "images_captioned": captioned,
                    "images_degraded": degraded,
                    "images_deduped": deduped,
                    "images_skipped_ocr": skipped_ocr,
                    "enabled": self._enabled,
                },
            )
        return out

    # ------------------------------------------------------------------
    # 单 chunk 流程
    # ------------------------------------------------------------------

    def _caption_one(
        self, chunk: Chunk, caption_cache: dict[str, str] | None = None
    ) -> tuple[Chunk, int, int, int, int]:
        """为单个含图 chunk 生成 caption，返回 (新 chunk, 成功数, 失败数, 去重数, OCR 跳过数)。

        ``caption_cache``（内容哈希 → 描述）跨 chunk 复用：同一次 transform
        内相同字节内容的图片只调一次 Vision（MRI3）；每个 image_id 仍写入
        各自 chunk 的 metadata 与占位符注入（位置语义不变）。OF2：位于
        ``metadata["ocr_pages"]`` 所列页上的图片在调用 Vision 前跳过（不计
        失败、不置 ``has_unprocessed_images``）。
        """
        metadata = dict(chunk.metadata)
        image_refs = metadata.get("image_refs") or []
        images_by_id = {
            img.get("id"): img
            for img in (metadata.get("images") or [])
            if isinstance(img, dict) and img.get("id")
        }
        # OF2（D3）：OCR 已回填页（1-based）上的图片全部跳过 Vision。
        ocr_pages = set()
        if self._skip_ocr_pages:
            raw_ocr_pages = metadata.get("ocr_pages") or []
            ocr_pages = {p for p in raw_ocr_pages if isinstance(p, int)}
        context = self._image_context(chunk.text)
        captions: dict[str, str] = {}
        failures = 0
        deduped = 0
        skipped_ocr = 0
        if not self._enabled or self._vision_llm is None:
            # 降级模式：保留引用，只打标记。
            metadata["has_unprocessed_images"] = True
            if self._enabled and self._llm_unavailable_reason:
                metadata["image_caption_fallback"] = self._llm_unavailable_reason
            return _copy(chunk, metadata), 0, len(image_refs), 0, 0
        for image_id in image_refs:
            ref = images_by_id.get(image_id)
            path = str(ref.get("path")) if ref else None
            if not path:
                self._logger.warning("image %s has no path record, skip", image_id)
                failures += 1
                continue
            if ocr_pages and isinstance(ref.get("page"), int) and ref["page"] + 1 in ocr_pages:
                # OCR 已为该页补全文字：整页图不再重复描述（OF2，D3）。
                skipped_ocr += 1
                continue
            if not Path(path).exists():
                self._logger.warning("image %s file missing: %s", image_id, path)
                failures += 1
                continue
            if caption_cache is not None:
                content_sha = self._content_sha(path)
                if content_sha is not None and content_sha in caption_cache:
                    captions[image_id] = caption_cache[content_sha]
                    deduped += 1
                    continue
            try:
                prompt = self._prompt.replace("{image_context}", context)
                response = self._vision_llm.chat_with_image(prompt, path)
                caption = (response.content or "").strip()
            except Exception as exc:
                self._logger.warning("caption image %s failed: %s", image_id, exc)
                failures += 1
                continue
            if not caption:
                self._logger.warning("caption image %s got empty response", image_id)
                failures += 1
                continue
            captions[image_id] = caption
            if caption_cache is not None and content_sha is not None:
                caption_cache[content_sha] = caption
        if captions:
            metadata["image_captions"] = captions
        if failures:
            metadata["has_unprocessed_images"] = True
        text = chunk.text
        if captions and self._inject_into_text:
            text = self._inject_captions(chunk.text, captions)
        return _copy(chunk, metadata, text=text), len(captions), failures, deduped, skipped_ocr

    def _content_sha(self, path: str) -> str | None:
        """图片字节内容哈希（读取失败返回 None，调用方照常走 Vision）。"""
        try:
            return hashlib.sha256(Path(path).read_bytes()).hexdigest()
        except OSError as exc:
            self._logger.debug("content hash failed for %s: %s", path, exc)
            return None

    def _inject_captions(self, text: str, captions: dict[str, str]) -> str:
        """把 caption 追加到对应占位符之后（``[IMAGE: {id}]\\n[图片描述: ...]``）。

        逐 id 字面替换，不误伤其他占位符；未在正文出现的 id 跳过（保持
        metadata 契约不变）；注入不改动 ``start_offset`` / ``end_offset``
        （保持注入前文档级近似语义，见规格 §3.5）。
        """
        for image_id, caption in captions.items():
            placeholder = f"[IMAGE: {image_id}]"
            if placeholder not in text:
                continue
            replacement = f"{placeholder}\n[图片描述: {self._truncate(caption)}]"
            text = text.replace(placeholder, replacement)
        return text

    def _truncate(self, caption: str) -> str:
        """注入正文的描述长度上限（超出截断加省略号；metadata 存原文）。"""
        limit = self._max_caption_chars
        if limit <= 0 or len(caption) <= limit:
            return caption
        return caption[:limit] + "…"

    @staticmethod
    def _image_context(text: str) -> str:
        """图片所在 chunk 的上下文文本（截断防 prompt 超长）。"""
        compact = text.strip()
        if len(compact) > _CONTEXT_MAX_CHARS:
            compact = compact[:_CONTEXT_MAX_CHARS] + "…"
        return compact


def _copy(chunk: Chunk, metadata: dict, *, text: str | None = None) -> Chunk:
    return Chunk(
        id=chunk.id,
        text=chunk.text if text is None else text,
        metadata=metadata,
        start_offset=chunk.start_offset,
        end_offset=chunk.end_offset,
        source_ref=chunk.source_ref,
    )
