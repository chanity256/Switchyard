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

**分型 prompt 与兜底链**（CTP3，IMAGE_CAPTION_TYPE_PROMPTS_SPEC §3.3）：
``type_aware_prompts`` 启用后，每张需描述的图先经 ``_image_type`` 判型
（判型调用、枚举解析与缓存由 CTP2 提供挂接实现），再按类型选
``config/prompts/image_captioning_{table,chart,diagram}.txt`` 专用模板
描述；``other`` 与分型模板缺失 / 为空的类型一律回落当前生效的通用 prompt
（``prompt_path`` → 内置兜底）。描述调用异常 / 空响应仍按既有单图失败
语义处理（D5：计失败、置 ``has_unprocessed_images``），不追加第三次
（通用 prompt）调用。构造参数 ``type_prompts=`` / ``classify_prompt=``
供测试注入；``prompt=`` 仍只覆盖通用 prompt。

**图表判型**（CTP2，IMAGE_CAPTION_TYPE_PROMPTS_SPEC §3.2）：
``type_aware_prompts.enabled``（默认 false）且 Captioner 启用时，每张需
描述的图先经 Vision 判型：prompt 取
``type_aware_prompts.classify_prompt_path``（缺失 / 为空用内置
``_DEFAULT_CLASSIFY_PROMPT``；按 D4 不含 ``{image_context}``，只要求输出
固定四类 ``table`` / ``chart`` / ``diagram`` / ``other`` 之一），
``max_tokens`` 取 ``classify_max_tokens`` 封顶。响应剥首尾空白与标点、转
小写后按词边界取最左命中的枚举词（``_parse_image_type``；flowchart /
notable 等子串撞车不误判）；异常 / 空 / 不可解析回落 ``other`` 并计
``classify_failed``，描述仍照常进行（D5：不追加第三次调用），且失败的
``other`` 同样写入 ``type_cache``（R-CTP3-01 统一缓存口径：同内容一次
``transform`` 内判型最多一次，复用图的 metadata 类型与已生成的通用描述
一致）。判型结果按图片字节 SHA256 在同一次 ``transform`` 内复用
（``type_cache``，与 MRI3 caption 缓存同作用域；caption 缓存命中时类型
一并复用，不再判型），写入 ``metadata["image_types"][image_id]``（OCR
跳过 / 路径缺失的图片不写；开关关闭不出现该键）；trace transform details
追加 ``image_types``（各类计数）、``classifications_deduped``、
``classify_failed``，既有键语义不变。
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

from core.settings import Settings
from core.trace.token_usage import UsageAccumulator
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

#: CTP3（D2）：分型模板只覆盖这三个类型；``other`` 与未知类型一律回落
#: 通用 prompt，不可经配置扩展（与 settings.TYPE_AWARE_PROMPT_TYPES 同源）。
_TYPE_PROMPT_KEYS = ("table", "chart", "diagram")

#: CTP2（D2）：判型输出固定四类，不可配置扩展；解析按词边界取最左命中
#: 的枚举词（R-CTP2-01），模型自述 ``other`` 属成功解析。
_IMAGE_TYPES = ("table", "chart", "diagram", "other")

#: 判型响应两侧需剥除的空白与标点（含中文标点，§3.2「去首尾空白与标点」）。
_TYPE_STRIP_CHARS = (
    " \t\r\n\v\f'\"`*~.,;:!?()[]{}<>\\/"
    "—…·、。，！？：；「」『』（）《》【】〔〕"
)

#: CTP2：判型 prompt 内置兜底（classify_prompt_path 缺失 / 为空时使用）。
#: 按 D4 不含 ``{image_context}``，只要求输出 D2 枚举单词之一。
_DEFAULT_CLASSIFY_PROMPT = (
    "你是一位专业的图像理解助手。请判断给定图片属于以下哪种类型，"
    "只输出一个英文单词，不要输出任何其他内容：\n"
    "table（表格截图、图片化表格）、chart（折线图、柱状图、饼图等数据图表）、"
    "diagram（流程图、架构图、思维导图、关系图）、"
    "other（截图、插图、照片、地图等其他图片）。"
)


#: 判型响应按词边界匹配枚举词（R-CTP2-01）：子串查找会把 flowchart 误判为
#: chart、notable 误判为 table，故只接受两侧非小写字母界定的完整单词，
#: 取最左命中（同一位置按枚举声明顺序优先）。枚举单一来源（R-CTP2-04）：
#: 正则由 ``_IMAGE_TYPES`` 生成，避免两处各写一份固定四类。
_TYPE_WORD_RE = re.compile(r"(?<![a-z])(" + "|".join(_IMAGE_TYPES) + r")(?![a-z])")


def _parse_image_type(text: str) -> str | None:
    """解析判型响应（§3.2）：去首尾空白与标点、转小写，取最左词边界命中。

    无枚举词（含空响应与 flowchart / notable 等子串撞车文本）返回
    ``None``，由调用方回落 ``other`` 并计 ``classify_failed``；模型自述
    ``other`` 属成功解析，不计失败。
    """
    cleaned = (text or "").lower().strip(_TYPE_STRIP_CHARS)
    match = _TYPE_WORD_RE.search(cleaned)
    return match.group(1) if match else None


@dataclass
class _CaptionOutcome:
    """单 chunk caption 结果（``transform`` 聚合用，CTP2 扩展判型计数）。"""

    chunk: Chunk
    ok: int = 0
    failed: int = 0
    deduped: int = 0
    skipped_ocr: int = 0
    # CTP2：type_cache 命中复用数 / 判型异常与不可解析数。
    classify_deduped: int = 0
    classify_failed: int = 0
    # 判型过的图片类型计数（trace ``image_types`` 聚合源）。
    type_counts: dict[str, int] = field(default_factory=dict)


class ImageCaptioner(BaseTransform):
    """Vision LLM 图片 caption 生成器（禁用/失败降级，不阻塞 ingestion）。"""

    name = "image_captioner"

    def __init__(
        self,
        settings: Settings,
        vision_llm: BaseVisionLLM | None = None,
        *,
        prompt: str | None = None,
        type_prompts: dict[str, str] | None = None,
        classify_prompt: str | None = None,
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
        # CTP3：分型 prompt 模板。构造参数 type_prompts= 注入优先（测试用，
        # ``other`` 等非 D2 枚举键直接忽略，且保持免 IO）；否则仅在
        # type_aware 开启时按 type_aware_prompts.prompts 配置路径逐类型加载
        # （R-CTP2-03：开关关闭不读模板文件，基线路径零新增 IO 与告警噪声）。
        # 文件缺失 / 为空的类型不进 dict，选型时回落当前生效的通用 prompt
        # （§3.3 兜底链），与通用 prompt 的加载口径一致。
        tap_cfg = settings.ingestion.image_captioner.type_aware_prompts
        self._type_aware = bool(tap_cfg.enabled)
        self._classify_max_tokens = tap_cfg.classify_max_tokens
        if type_prompts is not None:
            self._type_prompts: dict[str, str] = {
                key: value.strip()
                for key, value in type_prompts.items()
                if key in _TYPE_PROMPT_KEYS and value and value.strip()
            }
        elif self._type_aware:
            self._type_prompts = self._load_type_prompts(tap_cfg.prompts)
        else:
            self._type_prompts = {}
        # 判型 prompt（CTP2）：构造参数 classify_prompt= 注入优先（测试用）；
        # 否则按 type_aware_prompts.classify_prompt_path 配置加载，缺失 / 为空
        # 用内置 _DEFAULT_CLASSIFY_PROMPT 兜底（与通用 prompt 加载口径一致）。
        # 开关关闭时不读判型文件（避免基线路径新增告警噪声），注入值仍保留。
        self._classify_prompt: str | None = classify_prompt
        if self._type_aware and self._classify_prompt is None:
            self._classify_prompt = self._load_prompt(
                tap_cfg.classify_prompt_path, fallback=_DEFAULT_CLASSIFY_PROMPT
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

    def _load_prompt(self, prompt_path: str, *, fallback: str = _DEFAULT_PROMPT) -> str:
        """读取 prompt 模板；失败时用内置兜底（保证可用性优先于可配置性）。"""
        try:
            content = Path(prompt_path).read_text(encoding="utf-8")
        except OSError as exc:
            self._logger.warning("prompt file unreadable (%s), use builtin default", exc)
            return fallback
        content = content.strip()
        return content or fallback

    def _load_type_prompts(self, prompt_paths: dict[str, str]) -> dict[str, str]:
        """按配置路径读取分型模板（CTP3）。

        文件缺失 / 读取失败 / 内容为空的类型直接省略——不在此处用通用 prompt
        占位，选型时（``_prompt_for_type``）统一回落，保证「分型模板缺失 /
        为空 → 当前生效的通用 prompt」的兜底链单一出口。
        """
        templates: dict[str, str] = {}
        for key in _TYPE_PROMPT_KEYS:
            path = prompt_paths.get(key)
            if not path:
                continue
            try:
                content = Path(path).read_text(encoding="utf-8").strip()
            except OSError as exc:
                self._logger.warning(
                    "type prompt file unreadable (type=%s path=%s), fallback to generic: %s",
                    key, path, exc,
                )
                continue
            if content:
                templates[key] = content
        return templates

    def _prompt_for_type(self, image_type: str) -> str:
        """按图片类型选 prompt 模板（CTP3 兜底链）。

        ``table`` / ``chart`` / ``diagram`` 命中已加载的分型模板；``other``、
        未知类型与模板缺失 / 为空的类型回落当前生效的通用 prompt
        （``prompt_path`` → ``_DEFAULT_PROMPT``），与基线行为一致。
        返回的是含 ``{image_context}`` 的模板原文，由调用方替换上下文。
        """
        if image_type in _TYPE_PROMPT_KEYS:
            template = self._type_prompts.get(image_type)
            if template:
                return template
        return self._prompt

    def _image_type(
        self,
        path: str,
        *,
        usage_acc: UsageAccumulator | None = None,
        classify_acc: UsageAccumulator | None = None,
    ) -> tuple[str, bool]:
        """图片类型判定挂接点（CTP2，IMAGE_CAPTION_TYPE_PROMPTS_SPEC §3.2）。

        分型选型（``_prompt_for_type``）每次都经本挂接点取类型；开关
        （``type_aware_prompts.enabled``）只门控真实判型——关闭时直接返回
        ``("other", True)``（不调 Vision、不写缓存，§3.1 基线路径逐字节
        不变），开启时经 ``_classify_image`` 调 Vision 判型。返回
        ``(D2 枚举单词, 是否成功解析)`` 元组：异常 / 空 / 不可解析回落
        ``other``（D5：描述照常进行，不追加第三次调用），失败与否由返回值
        直接传给调用方用局部变量计数（无实例字段，并发摄取下无竞态，
        R-CTP3-02）。TUS3：``usage_acc`` / ``classify_acc`` 透传给判型调用
        记录用量（无调用则不动累加器）。
        """
        if not self._type_aware:
            return "other", True
        return self._classify_image(path, usage_acc=usage_acc, classify_acc=classify_acc)

    def _classify_image(
        self,
        path: str,
        *,
        usage_acc: UsageAccumulator | None = None,
        classify_acc: UsageAccumulator | None = None,
    ) -> tuple[str, bool]:
        """判型调用与枚举解析（§3.2，D2/D4）：返回 ``(类型, 是否成功解析)``。

        按 D4 只看图片本身、不带 chunk 上下文，使按内容哈希缓存安全；
        ``max_tokens`` 取 ``classify_max_tokens`` 封顶。异常 / 空响应 /
        不可解析一律 ``(other, False)``；调用方对失败同样把 ``other`` 写入
        ``type_cache``（R-CTP3-01 统一缓存口径：同内容一次 transform 内判型
        最多一次，metadata 类型与已缓存的通用描述一致），仅计
        ``classify_failed``。成功解析（含模型自述 ``other``）返回
        ``(类型, True)``，``type_cache`` 写入同由调用方完成。TUS3：拿到响应
        （含不可解析）即把 usage 记入两个累加器；调用异常（无响应）不计入
        （TOKEN_USAGE_STATS_SPEC §3.2 失败调用语义）。
        """
        try:
            assert self._vision_llm is not None  # 仅 enabled 且 LLM 可用时被调用
            # type_aware 开启时构造期已保证非空；直调兜底内置 prompt。
            classify_prompt = self._classify_prompt or _DEFAULT_CLASSIFY_PROMPT
            response = self._vision_llm.chat_with_image(
                classify_prompt, path, max_tokens=self._classify_max_tokens
            )
        except Exception as exc:
            self._logger.warning("classify image %s failed: %s", path, exc)
            return "other", False
        if usage_acc is not None:
            usage_acc.add(response.usage)
        if classify_acc is not None:
            classify_acc.add(response.usage)
        raw = response.content or ""
        parsed = _parse_image_type(raw)
        if parsed is None:
            # 隐私（R-CTP2-02）：Vision 响应由文档图片内容生成，不得整段
            # 写入日志；只记 path 与响应长度。
            self._logger.warning(
                "classify image %s unparseable response (len=%d), fallback to other",
                path, len(raw),
            )
            return "other", False
        return parsed, True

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
        classify_deduped = 0
        classify_failed = 0
        type_counts: dict[str, int] = {}
        # TUS3（D2/D6）：每次 transform 两个累加器——全部 Vision 调用（判型 +
        # 描述）入 ``usage_acc``，判型分量另入 ``classify_acc``；去重 / 跳过 /
        # 缓存命中不产生调用，``calls`` 即实际调用次数；无调用时不出键。
        usage_acc = UsageAccumulator()
        classify_acc = UsageAccumulator()
        # MRI3：同一次 transform 内按图片字节内容哈希复用描述，同内容只调
        # 一次 Vision（跨文档不复用——上下文差异，规格 §2.2）。
        caption_cache: dict[str, str] = {}
        # CTP2：判型结果缓存与 caption 缓存同作用域（一次 transform），
        # caption 缓存命中时类型一并复用，不再判型。
        type_cache: dict[str, str] = {}
        for chunk in chunks:
            image_refs = chunk.metadata.get("image_refs")
            if not image_refs:
                out.append(chunk)
                continue
            try:
                outcome = self._caption_one(
                    chunk, caption_cache, type_cache,
                    usage_acc=usage_acc, classify_acc=classify_acc,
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
            captioned += outcome.ok
            degraded += outcome.failed
            deduped += outcome.deduped
            skipped_ocr += outcome.skipped_ocr
            classify_deduped += outcome.classify_deduped
            classify_failed += outcome.classify_failed
            for image_type, count in outcome.type_counts.items():
                type_counts[image_type] = type_counts.get(image_type, 0) + count
            out.append(outcome.chunk)
        if trace is not None:
            details: dict = {
                "chunks_in": len(chunks),
                "chunks_out": len(out),
                "images_captioned": captioned,
                "images_degraded": degraded,
                "images_deduped": deduped,
                "images_skipped_ocr": skipped_ocr,
                "enabled": self._enabled,
            }
            if self._type_aware and self._enabled and self._vision_llm is not None:
                # CTP2：判型新键只在确实进入判型路径时出现（R-CTP3-03：
                # Captioner 关闭或 Vision 工厂失败走降级早退、未判型，不
                # 追加空键）；既有键语义不变（§3.5）。
                details["image_types"] = dict(type_counts)
                details["classifications_deduped"] = classify_deduped
                details["classify_failed"] = classify_failed
            # TUS3：token_usage 只在发生过 Vision 调用时出现（D6）；判型分量
            # 同口径——type_aware 开启但全部图片被跳过 / 去重时不判型，不出键。
            token_usage = usage_acc.to_details()
            if token_usage is not None:
                details["token_usage"] = token_usage
            classify_token_usage = classify_acc.to_details()
            if classify_token_usage is not None:
                details["classify_token_usage"] = classify_token_usage
            trace.record_stage("transform", method=self.name, details=details)
        return out

    # ------------------------------------------------------------------
    # 单 chunk 流程
    # ------------------------------------------------------------------

    def _caption_one(
        self,
        chunk: Chunk,
        caption_cache: dict[str, str] | None = None,
        type_cache: dict[str, str] | None = None,
        *,
        usage_acc: UsageAccumulator | None = None,
        classify_acc: UsageAccumulator | None = None,
    ) -> _CaptionOutcome:
        """为单个含图 chunk 生成 caption，返回 ``_CaptionOutcome``。

        ``caption_cache``（内容哈希 → 描述）跨 chunk 复用：同一次 transform
        内相同字节内容的图片只调一次 Vision（MRI3）；每个 image_id 仍写入
        各自 chunk 的 metadata 与占位符注入（位置语义不变）。OF2：位于
        ``metadata["ocr_pages"]`` 所列页上的图片在调用 Vision 前跳过（不计
        失败、不置 ``has_unprocessed_images``）。CTP2：``type_aware_prompts
        .enabled`` 时每张图先判型（``_image_type``，D4 不带上下文），结果写
        ``metadata["image_types"]``；type_cache 命中复用（含 caption 缓存
        命中场景），判型失败回落 ``other`` 照常描述（D5 不追加调用）。
        TUS3：``usage_acc`` 汇总判型与描述两次调用的 usage，``classify_acc``
        只记判型分量（TOKEN_USAGE_STATS_SPEC §3.3）。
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
        classify_deduped = 0
        classify_failed = 0
        image_types: dict[str, str] = {}
        type_counts: dict[str, int] = {}
        if not self._enabled or self._vision_llm is None:
            # 降级模式：保留引用，只打标记（不判型，image_types 不出现）。
            metadata["has_unprocessed_images"] = True
            if self._enabled and self._llm_unavailable_reason:
                metadata["image_caption_fallback"] = self._llm_unavailable_reason
            return _CaptionOutcome(chunk=_copy(chunk, metadata), failed=len(image_refs))
        for image_id in image_refs:
            ref = images_by_id.get(image_id)
            path = str(ref.get("path")) if ref else None
            if not path:
                self._logger.warning("image %s has no path record, skip", image_id)
                failures += 1
                continue
            if ocr_pages and isinstance(ref.get("page"), int) and ref["page"] + 1 in ocr_pages:
                # OCR 已为该页补全文字：整页图不再重复描述（OF2，D3）；
                # 跳过发生在判型之前，不写 image_types（§3.5）。
                skipped_ocr += 1
                continue
            if not Path(path).exists():
                self._logger.warning("image %s file missing: %s", image_id, path)
                failures += 1
                continue
            need_sha = caption_cache is not None or self._type_aware
            content_sha = self._content_sha(path) if need_sha else None
            # CTP2 判型（D4）：分型选型每次经 _image_type 取类型，但真实判型
            # 调用、type_cache 复用与 image_types 写入仅在开关打开时发生
            # （§3.1 关闭 = 基线路径，§3.5 关闭不出现该键）。type_cache 命中
            # （含 caption 缓存命中场景）直接复用、不再判型；失败 / 不可解析
            # 回落 other 照常描述（D5）。
            image_type = "other"
            if (
                self._type_aware
                and type_cache is not None
                and content_sha is not None
                and content_sha in type_cache
            ):
                image_type = type_cache[content_sha]
                classify_deduped += 1
            elif self._type_aware:
                image_type, classify_ok = self._image_type(
                    path, usage_acc=usage_acc, classify_acc=classify_acc
                )
                if not classify_ok:
                    classify_failed += 1
                # R-CTP3-01 统一缓存口径：判型失败回落的 other 同样作为该
                # 内容哈希的判型结果缓存，保证同内容一次 transform 内判型
                # 最多一次，且后续复用图的 metadata 类型与已按通用 prompt
                # 生成的描述一致（不会出现「描述是通用的、类型却标专用」）。
                if type_cache is not None and content_sha is not None:
                    type_cache[content_sha] = image_type
            if self._type_aware and type_cache is not None:
                # 判型过的图（含缓存复用）写入 metadata 与计数（§3.5）。
                image_types[image_id] = image_type
                type_counts[image_type] = type_counts.get(image_type, 0) + 1
            if caption_cache is not None:
                if content_sha is not None and content_sha in caption_cache:
                    captions[image_id] = caption_cache[content_sha]
                    deduped += 1
                    continue
            prompt_template = self._prompt_for_type(image_type)
            try:
                prompt = prompt_template.replace("{image_context}", context)
                response = self._vision_llm.chat_with_image(prompt, path)
                if usage_acc is not None:
                    usage_acc.add(response.usage)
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
        if image_types:
            # CTP2（D3）：只增键，与 image_captions 平行；OCR 跳过 / 路径
            # 缺失的图片不写，开关关闭整键不出现。
            metadata["image_types"] = image_types
        if failures:
            metadata["has_unprocessed_images"] = True
        text = chunk.text
        if captions and self._inject_into_text:
            text = self._inject_captions(chunk.text, captions)
        return _CaptionOutcome(
            chunk=_copy(chunk, metadata, text=text),
            ok=len(captions),
            failed=failures,
            deduped=deduped,
            skipped_ocr=skipped_ocr,
            classify_deduped=classify_deduped,
            classify_failed=classify_failed,
            type_counts=type_counts,
        )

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
