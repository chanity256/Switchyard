"""``ingestion.transform.ImageCaptioner`` 判型与分型 prompt 测试（CTP2 + CTP3）。

覆盖 IMAGE_CAPTION_TYPE_PROMPTS_SPEC §3.2 / §3.3 / §3.5 / §4：

- **CTP2 判型阶段**（文件末尾「CTP2：判型阶段」段）：判型调用次数与
  ``max_tokens``；四类解析与 ``other`` 兜底；``classify_failed`` 计数；
  同内容图片判型只调一次（``classifications_deduped``）；``image_types``
  metadata 写入与 OCR 跳过 / 路径缺失图片不写；trace 新键只在开关打开时
  出现；判型 prompt 配置加载与内置兜底。
- **CTP3 分型 prompt 与兜底链**：各类型（table / chart / diagram）命中对应
  分型模板；``other`` 与未知类型回落通用 prompt；兜底链（模板缺失 / 为空 →
  通用 prompt → 内置兜底）；构造参数注入；D5 失败语义；MRI4 语义在分型
  路径下不变。

分型路径经真实判型链路驱动（CTP2 的 ``_image_type`` 判型调用 + 枚举解析）：
fake Vision 按调用特征路由——带 ``max_tokens`` 的是判型调用（返回预设类型），
其余为描述调用（返回 caption），与规格 §4「fake Vision LLM 按 prompt 内容
路由」口径一致。
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from core.settings import load_settings
from core.trace.trace_context import TraceContext
from core.types import Chunk
from ingestion.transform.image_captioner import (
    _DEFAULT_CLASSIFY_PROMPT,
    ImageCaptioner,
    _DEFAULT_PROMPT,
)
from libs.llm import BaseVisionLLM, ChatResponse

_VALID_YAML = dedent(
    """\
    llm:
      provider: azure
      model: gpt-4o
    embedding:
      provider: openai
      model: text-embedding-3-small
    vision_llm:
      provider: azure
      model: gpt-4o
    vector_store:
      backend: chroma
    retrieval:
      sparse_backend: bm25
      fusion_algorithm: rrf
    rerank:
      backend: none
    evaluation:
      backends: [custom]
    """
)

_TABLE_TEMPLATE = "表格专用模板：请描述行列结构与关键取值。上下文：{image_context}"
_CHART_TEMPLATE = "图表专用模板：请描述趋势方向或类别对比。上下文：{image_context}"
_DIAGRAM_TEMPLATE = "关系图专用模板：请描述节点与 A → B 关系。上下文：{image_context}"

_TYPED_TEMPLATES = {
    "table": _TABLE_TEMPLATE,
    "chart": _CHART_TEMPLATE,
    "diagram": _DIAGRAM_TEMPLATE,
}

# 分型路径下 Vision 收到的上下文（_image_context 对 chunk 正文 strip 的结果）。
_CHUNK_CONTEXT = "正文开始。\n\n[IMAGE: img_0]\n\n后续内容。"

# 仅开启 type_aware（分型模板走构造参数注入）的配置行。
_TAP_ON_YAML = "    type_aware_prompts:\n      enabled: true\n"


def _load_settings(tmp_path: Path, ingestion_yaml: str = ""):
    path = Path(tmp_path) / "settings.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_VALID_YAML + ingestion_yaml, encoding="utf-8")
    return load_settings(path)


def _enabled_settings(tmp_path: Path, *, type_aware_yaml: str = ""):
    """Captioner 开启；``type_aware_yaml`` 追加 image_captioner 下的其他配置行。"""
    return _load_settings(
        tmp_path,
        "\ningestion:\n  image_captioner:\n    enabled: true\n" + type_aware_yaml,
    )


def _typed_settings(
    tmp_path: Path,
    *,
    template_files: dict[str, str] | None = None,
    prompt_paths: dict[str, str] | None = None,
):
    """Captioner 开启 + type_aware 开启，prompts 逐类型指向指定路径。

    ``template_files[type]`` 存在时写模板文件；``prompt_paths[type]`` 覆盖
    默认路径（默认 ``<tmp>/<type>.txt``）。未列出的类型指向未写入的默认
    路径（文件缺失场景）。注意：yaml ``prompts`` 未列出的键会回落 settings
    dataclass 默认路径（仓库模板文件），测试要验证「文件缺失回落」时必须
    显式列出全部三个键。
    """
    template_files = template_files or {}
    prompt_paths = prompt_paths or {}
    block = "    type_aware_prompts:\n      enabled: true\n      prompts:\n"
    for key in ("table", "chart", "diagram"):
        target = Path(prompt_paths.get(key, tmp_path / f"{key}.txt"))
        if key in template_files:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(template_files[key], encoding="utf-8")
        block += f"        {key}: {target}\n"
    return _enabled_settings(tmp_path, type_aware_yaml=block)


def _image_chunk(tmp_path: Path, *, image_id: str = "img_0") -> Chunk:
    img_path = tmp_path / f"{image_id}.png"
    img_path.write_bytes(b"\x89PNG\r\n\x1a\nfakepng")
    return Chunk(
        id="doc_0000_ab12cd34",
        text=f"正文开始。\n\n[IMAGE: {image_id}]\n\n后续内容。",
        metadata={
            "source_path": "docs/sample.md",
            "doc_type": "markdown",
            "chunk_index": 0,
            "images": [{"id": image_id, "path": str(img_path)}],
            "image_refs": [image_id],
        },
        start_offset=0,
        end_offset=100,
        source_ref="doc" + "0" * 61,
    )


class _MockVisionLLM(BaseVisionLLM):
    """按调用特征路由的 fake Vision：带 ``max_tokens`` = 判型，其余 = 描述。"""

    def __init__(
        self,
        caption: str = "通用描述。",
        classify_type: str = "other",
        *,
        classify_error: Exception | None = None,
        caption_error: Exception | None = None,
    ):
        self.caption = caption
        self.classify_type = classify_type
        self.classify_error = classify_error
        self.caption_error = caption_error
        self.calls: list[tuple[str, str, dict]] = []

    def chat(self, messages, *, trace=None, **kwargs):
        raise AssertionError("ImageCaptioner should call chat_with_image")

    def chat_with_image(self, text, image, *, trace=None, **kwargs):
        self.calls.append((text, str(image), dict(kwargs)))
        if kwargs.get("max_tokens") is not None:
            if self.classify_error is not None:
                raise self.classify_error
            return ChatResponse(content=self.classify_type, model="mock-vision")
        if self.caption_error is not None:
            raise self.caption_error
        return ChatResponse(content=self.caption, model="mock-vision")


# ---------------------------------------------------------------------------
# 各类型命中对应模板 / other 回落
# ---------------------------------------------------------------------------


def test_prompt_for_type_hits_typed_templates(tmp_path):
    captioner = ImageCaptioner(
        _load_settings(tmp_path), type_prompts=dict(_TYPED_TEMPLATES)
    )
    assert captioner._prompt_for_type("table") == _TABLE_TEMPLATE
    assert captioner._prompt_for_type("chart") == _CHART_TEMPLATE
    assert captioner._prompt_for_type("diagram") == _DIAGRAM_TEMPLATE


def test_prompt_for_type_other_and_unknown_fall_back_to_generic(tmp_path):
    captioner = ImageCaptioner(
        _load_settings(tmp_path), type_prompts=dict(_TYPED_TEMPLATES)
    )
    assert captioner._prompt_for_type("other") == captioner._prompt
    assert captioner._prompt_for_type("chart_trend") == captioner._prompt
    assert captioner._prompt_for_type("") == captioner._prompt


def test_typed_caption_flow_uses_typed_template_and_injects_normally(tmp_path):
    """真实判型链路判 table：先判型 1 次，再按分型模板描述并照常注入。"""
    llm = _MockVisionLLM(caption="三行两列表格，对比 A 与 B 的数值。", classify_type="table")
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
        vision_llm=llm,
        type_prompts=dict(_TYPED_TEMPLATES),
    ).transform([chunk])[0]

    assert len(llm.calls) == 2  # 判型 1 次 + 描述 1 次
    classify_prompt, _, classify_kwargs = llm.calls[0]
    assert classify_kwargs.get("max_tokens") == 16  # classify_max_tokens 缺省
    typed_prompt, _, typed_kwargs = llm.calls[1]
    assert "max_tokens" not in typed_kwargs
    assert typed_prompt == _TABLE_TEMPLATE.replace("{image_context}", _CHUNK_CONTEXT)
    assert "[IMAGE: img_0]\n[图片描述: 三行两列表格，对比 A 与 B 的数值。]" in out.text
    assert out.metadata["image_captions"]["img_0"] == "三行两列表格，对比 A 与 B 的数值。"
    assert "has_unprocessed_images" not in out.metadata


def test_chart_and_diagram_types_hit_own_templates(tmp_path):
    """chart / diagram 判型命中各自模板（分型选择按类型分派）。"""
    chunk = _image_chunk(tmp_path)
    for classify_type, template in (("chart", _CHART_TEMPLATE), ("diagram", _DIAGRAM_TEMPLATE)):
        llm = _MockVisionLLM(caption="描述。", classify_type=classify_type)
        out = ImageCaptioner(
            _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
            vision_llm=llm,
            type_prompts=dict(_TYPED_TEMPLATES),
        ).transform([chunk])[0]
        assert llm.calls[1][0] == template.replace("{image_context}", _CHUNK_CONTEXT)
        assert "[图片描述: 描述。]" in out.text


# ---------------------------------------------------------------------------
# 兜底链：模板缺失 / 为空 → 通用 prompt
# ---------------------------------------------------------------------------


def test_injected_missing_type_falls_back_to_generic(tmp_path):
    captioner = ImageCaptioner(
        _load_settings(tmp_path),
        type_prompts={"table": _TABLE_TEMPLATE},
    )
    assert captioner._prompt_for_type("table") == _TABLE_TEMPLATE
    assert captioner._prompt_for_type("chart") == captioner._prompt
    assert captioner._prompt_for_type("diagram") == captioner._prompt


def test_missing_template_file_falls_back_to_generic(tmp_path):
    """chart 文件缺失、diagram 文件为空：两者回落通用 prompt，table 正常加载。"""
    settings = _typed_settings(
        tmp_path,
        template_files={"table": _TABLE_TEMPLATE, "diagram": ""},
    )
    captioner = ImageCaptioner(settings)
    assert set(captioner._type_prompts.keys()) == {"table"}
    assert captioner._prompt_for_type("chart") == captioner._prompt
    assert captioner._prompt_for_type("diagram") == captioner._prompt
    assert captioner._prompt_for_type("table") == _TABLE_TEMPLATE


def test_missing_template_file_flow_uses_generic_prompt(tmp_path):
    """文件缺失回落不止发生在选型层：描述调用实际收到通用 prompt。"""
    llm = _MockVisionLLM(caption="通用描述。", classify_type="chart")
    chunk = _image_chunk(tmp_path)
    settings = _typed_settings(
        tmp_path,
        template_files={"table": _TABLE_TEMPLATE, "diagram": ""},
    )
    out = ImageCaptioner(settings, vision_llm=llm).transform([chunk])[0]
    assert len(llm.calls) == 2
    # chart 判型成功但模板缺失 → 描述调用收到当前生效的通用 prompt。
    assert llm.calls[1][0].replace("{image_context}", "") != _CHART_TEMPLATE.replace(
        "{image_context}", ""
    )
    assert "{image_context}" not in llm.calls[1][0]
    assert "[图片描述: 通用描述。]" in out.text


def test_all_template_files_missing_falls_back_to_generic(tmp_path):
    settings = _typed_settings(tmp_path)
    captioner = ImageCaptioner(settings)
    assert captioner._type_prompts == {}
    for image_type in ("table", "chart", "diagram", "other"):
        assert captioner._prompt_for_type(image_type) == captioner._prompt


def test_missing_generic_prompt_file_fallback_chain_uses_builtin(tmp_path):
    """通用 prompt 文件也缺失时，兜底链终点是内置 _DEFAULT_PROMPT。"""
    (tmp_path / "table.txt").write_text(_TABLE_TEMPLATE, encoding="utf-8")
    settings = _enabled_settings(
        tmp_path,
        type_aware_yaml=(
            "    prompt_path: does-not-exist/generic.txt\n"
            "    type_aware_prompts:\n      enabled: true\n      prompts:\n"
            f"        table: {tmp_path / 'table.txt'}\n"
            f"        chart: {tmp_path / 'absent_chart.txt'}\n"
            f"        diagram: {tmp_path / 'absent_diagram.txt'}\n"
        ),
    )
    captioner = ImageCaptioner(settings)
    assert captioner._prompt == _DEFAULT_PROMPT
    assert captioner._prompt_for_type("table") == _TABLE_TEMPLATE
    assert captioner._prompt_for_type("chart") == _DEFAULT_PROMPT
    assert captioner._prompt_for_type("other") == _DEFAULT_PROMPT


# ---------------------------------------------------------------------------
# 构造参数注入
# ---------------------------------------------------------------------------


def test_injected_type_prompts_override_config_paths(tmp_path):
    """配置路径指向不存在文件，type_prompts= 注入仍生效（真实判型判 diagram）。"""
    settings = _typed_settings(tmp_path)  # 不写任何模板文件
    llm = _MockVisionLLM(caption="节点 A → 节点 B。", classify_type="diagram")
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(
        settings,
        vision_llm=llm,
        type_prompts={"diagram": _DIAGRAM_TEMPLATE},
    ).transform([chunk])[0]
    assert len(llm.calls) == 2
    assert llm.calls[1][0] == _DIAGRAM_TEMPLATE.replace("{image_context}", _CHUNK_CONTEXT)
    assert out.metadata["image_captions"]["img_0"] == "节点 A → 节点 B。"


def test_injected_type_prompts_ignore_non_enum_keys(tmp_path):
    """``other`` 等非 D2 枚举键不可经注入扩展（D2：other 回落通用 prompt）。"""
    captioner = ImageCaptioner(
        _load_settings(tmp_path),
        type_prompts={"other": "OTHER 模板", "screenshot": "截图模板"},
    )
    assert captioner._type_prompts == {}
    assert captioner._prompt_for_type("other") == captioner._prompt


def test_injected_classify_prompt_stored_without_side_effect(tmp_path):
    """classify_prompt= 注入只影响判型调用，不影响通用 prompt 与分型选型。"""
    classify_prompt = "请判断图片类型：table / chart / diagram / other"
    llm = _MockVisionLLM(caption="描述。", classify_type="table")
    chunk = _image_chunk(tmp_path)
    settings = _enabled_settings(
        tmp_path,
        type_aware_yaml="    type_aware_prompts:\n      enabled: true\n",
    )
    out = ImageCaptioner(
        settings,
        vision_llm=llm,
        classify_prompt=classify_prompt,
        type_prompts=dict(_TYPED_TEMPLATES),
    ).transform([chunk])[0]
    assert llm.calls[0][0] == classify_prompt  # 判型用注入 prompt
    assert llm.calls[1][0] == _TABLE_TEMPLATE.replace("{image_context}", _CHUNK_CONTEXT)
    assert "[图片描述: 描述。]" in out.text


def test_classify_prompt_not_sent_by_description_call(tmp_path):
    """type_aware 开启：判型调用用注入 classify_prompt，描述调用不携带判型 prompt。"""
    llm = _MockVisionLLM(caption="通用描述。", classify_type="other")
    chunk = _image_chunk(tmp_path)
    settings = _enabled_settings(
        tmp_path,
        type_aware_yaml="    type_aware_prompts:\n      enabled: true\n",
    )
    ImageCaptioner(
        settings, vision_llm=llm, classify_prompt="请判断图片类型"
    ).transform([chunk])[0]
    assert len(llm.calls) == 2
    assert llm.calls[0][0] == "请判断图片类型"
    assert llm.calls[1][0] != "请判断图片类型"
    assert "max_tokens" not in llm.calls[1][2]


def test_type_aware_disabled_skips_classification(tmp_path):
    """type_aware 关闭：即使注入分型模板与判型 prompt，也只走通用 prompt 单次调用。"""
    llm = _MockVisionLLM(caption="通用描述。")
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(
        _enabled_settings(tmp_path),
        vision_llm=llm,
        classify_prompt="请判断图片类型",
        type_prompts=dict(_TYPED_TEMPLATES),
    ).transform([chunk])[0]
    assert len(llm.calls) == 1
    prompt, _, kwargs = llm.calls[0]
    assert "max_tokens" not in kwargs  # 不是判型调用
    assert prompt != "请判断图片类型"
    assert prompt.startswith("你是一位专业的图像理解助手") or "# 图片描述生成" in prompt
    assert "{image_context}" not in prompt
    assert "[图片描述: 通用描述。]" in out.text


def test_type_aware_off_does_not_read_template_files(tmp_path, caplog):
    # R-CTP2-03：type_aware 关闭时不读分型模板文件（基线路径零新增 IO 与
    # 告警噪声，与判型 prompt 加载同一门控口径）。
    settings = _enabled_settings(
        tmp_path,
        type_aware_yaml=(
            "    type_aware_prompts:\n"
            "      enabled: false\n"
            "      prompts:\n"
            f"        table: {tmp_path / 'absent_table.txt'}\n"
            f"        chart: {tmp_path / 'absent_chart.txt'}\n"
            f"        diagram: {tmp_path / 'absent_diagram.txt'}\n"
        ),
    )
    with caplog.at_level("WARNING", logger="switchyard.ingestion.image_captioner"):
        captioner = ImageCaptioner(settings)
    assert captioner._type_prompts == {}
    assert "type prompt file unreadable" not in caplog.text


def test_prompt_param_still_only_overrides_generic_prompt(tmp_path):
    """prompt= 只覆盖通用 prompt，不挤占分型模板（§3.3）。"""
    captioner = ImageCaptioner(
        _load_settings(tmp_path),
        prompt="自定义通用模板 {image_context}",
        type_prompts=dict(_TYPED_TEMPLATES),
    )
    assert captioner._prompt == "自定义通用模板 {image_context}"
    assert captioner._prompt_for_type("table") == _TABLE_TEMPLATE
    assert captioner._prompt_for_type("other") == "自定义通用模板 {image_context}"


# ---------------------------------------------------------------------------
# D5：描述失败不追加第三次（通用 prompt）调用
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["empty", "error"])
def test_typed_description_failure_no_generic_retry(tmp_path, mode):
    """分型描述异常 / 空响应：恰好 2 次调用（判型 + 分型描述），无通用 prompt 重试。"""
    llm = (
        _MockVisionLLM(caption="", classify_type="table")
        if mode == "empty"
        else _MockVisionLLM(
            classify_type="table", caption_error=RuntimeError("vision endpoint down")
        )
    )
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
        vision_llm=llm,
        type_prompts=dict(_TYPED_TEMPLATES),
    ).transform([chunk])[0]

    assert len(llm.calls) == 2
    assert llm.calls[1][0].startswith("表格专用模板")
    assert "image_captions" not in out.metadata
    assert out.metadata["has_unprocessed_images"] is True


def test_generic_flow_empty_response_also_single_call(tmp_path):
    """基线（判型回落 other）：空响应同样只 1 次描述调用，无重试（D5 对基线一致）。"""
    llm = _MockVisionLLM(caption="", classify_type="other")
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML), vision_llm=llm
    ).transform([chunk])[0]
    assert len(llm.calls) == 2  # 判型 1 次 + 描述 1 次
    assert "has_unprocessed_images" in out.metadata


# ---------------------------------------------------------------------------
# MRI4 语义不变（分型路径下）
# ---------------------------------------------------------------------------


def test_mri4_injection_format_and_truncation_with_typed_prompt(tmp_path):
    """分型 caption 注入格式 / max_caption_chars 截断 / metadata 原文，与 MRI4 一致。"""
    long_caption = "折" * 60
    llm = _MockVisionLLM(caption=long_caption, classify_type="chart")
    chunk = _image_chunk(tmp_path)
    settings = _load_settings(
        tmp_path,
        "\ningestion:\n  image_captioner:\n    enabled: true\n    max_caption_chars: 50\n"
        + _TAP_ON_YAML,
    )
    out = ImageCaptioner(
        settings, vision_llm=llm, type_prompts=dict(_TYPED_TEMPLATES)
    ).transform([chunk])[0]

    assert len(llm.calls) == 2
    assert llm.calls[1][0].startswith("图表专用模板")
    assert f"[IMAGE: img_0]\n[图片描述: {'折' * 50}…]" in out.text
    assert out.metadata["image_captions"]["img_0"] == long_caption


# ---------------------------------------------------------------------------
# CTP2：判型阶段（判型调用与解析、type_cache、image_types、trace 新键）
# ---------------------------------------------------------------------------


class _SequencedVisionLLM(_MockVisionLLM):
    """判型响应按序返回的 fake（验证失败回落 other 也入缓存、同内容不重试）。"""

    def __init__(self, classify_sequence: list, caption: str = "通用描述。"):
        super().__init__(caption=caption)
        self.classify_sequence = list(classify_sequence)

    def chat_with_image(self, text, image, *, trace=None, **kwargs):
        self.calls.append((text, str(image), dict(kwargs)))
        if kwargs.get("max_tokens") is not None:
            item = self.classify_sequence.pop(0)
            if isinstance(item, Exception):
                raise item
            return ChatResponse(content=item, model="mock-vision")
        return ChatResponse(content=self.caption, model="mock-vision")


def _ta_chunk(
    tmp_path: Path,
    page_of: dict[str, int],
    *,
    ocr_pages: list[int] | None = None,
    missing: set[str] | None = None,
    chunk_index: int = 0,
) -> Chunk:
    """构造含多页图片的 chunk：``page_of`` 为 {image_id: 0-based page}，
    ``missing`` 中的 id 不落盘（文件缺失场景）。"""
    images = []
    refs = []
    placeholders = []
    for i, (image_id, page) in enumerate(page_of.items()):
        path = tmp_path / f"{image_id}.png"
        if image_id not in (missing or set()):
            path.write_bytes(b"\x89PNG\r\n\x1a\n" + image_id.encode() * 4)
        images.append({"id": image_id, "path": str(path), "page": page})
        refs.append(image_id)
        placeholders.append(f"[IMAGE: {image_id}]")
    metadata: dict = {
        "source_path": "docs/sample.pdf",
        "doc_type": "pdf",
        "chunk_index": chunk_index,
        "images": images,
        "image_refs": refs,
    }
    if ocr_pages is not None:
        metadata["ocr_pages"] = list(ocr_pages)
    return Chunk(
        id=f"doc_000{chunk_index}_ab12cd34",
        text="正文。\n\n" + "\n\n".join(placeholders),
        metadata=metadata,
        start_offset=chunk_index * 10,
        end_offset=chunk_index * 10 + 100,
        source_ref="doc" + "0" * 61,
    )


def _ta_settings(
    tmp_path: Path,
    *,
    classify_prompt_path: str = "nonexistent/image_type_classify.txt",
    classify_max_tokens: int | None = None,
) -> object:
    """判型开启的配置（classify 文件默认缺失 → 内置兜底，与仓库文件无关）。"""
    extra = f"      classify_prompt_path: {classify_prompt_path}\n"
    if classify_max_tokens is not None:
        extra += f"      classify_max_tokens: {classify_max_tokens}\n"
    return _enabled_settings(
        tmp_path,
        type_aware_yaml="    type_aware_prompts:\n      enabled: true\n" + extra,
    )


def test_ctp2_classify_prompt_builtin_fallback_when_file_missing(tmp_path):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _MockVisionLLM(classify_type="table")
    ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform([chunk])
    assert llm.calls[0][0] == _DEFAULT_CLASSIFY_PROMPT  # 文件缺失 → 内置兜底
    assert llm.calls[0][2] == {"max_tokens": 16}  # 缺省 classify_max_tokens
    assert "max_tokens" not in llm.calls[1][2]  # 描述调用不带 max_tokens


def test_ctp2_classify_prompt_loaded_from_file(tmp_path):
    prompt_file = tmp_path / "classify.txt"
    prompt_file.write_text("判型：输出 table/chart/diagram/other。", encoding="utf-8")
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _MockVisionLLM(classify_type="other")
    ImageCaptioner(
        _ta_settings(tmp_path, classify_prompt_path=str(prompt_file)),
        vision_llm=llm,
    ).transform([chunk])
    assert llm.calls[0][0] == "判型：输出 table/chart/diagram/other。"


def test_ctp2_classify_max_tokens_from_config(tmp_path):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _MockVisionLLM(classify_type="chart")
    ImageCaptioner(
        _ta_settings(tmp_path, classify_max_tokens=32), vision_llm=llm
    ).transform([chunk])
    assert llm.calls[0][2] == {"max_tokens": 32}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("table", "table"),
        ("  Chart。", "chart"),
        ("这是一张 Diagram！", "diagram"),
        ("other", "other"),
        ("**TABLE**", "table"),
        ("chart, not table", "chart"),  # 按出现位置取最先命中的枚举词（§3.2）
    ],
)
def test_ctp2_parse_enum_responses(tmp_path, raw, expected):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _SequencedVisionLLM(classify_sequence=[raw])
    out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform([chunk])
    assert out[0].metadata["image_types"] == {"img_0": expected}
    assert "has_unprocessed_images" not in out[0].metadata


@pytest.mark.parametrize(
    "raw",
    [
        "This is a flowchart.",  # flowchart 内嵌 chart，不得误判为 chart
        "a notable example",  # notable 内嵌 table
        "another one",  # another 内嵌 other
        "comfortable tablecloth",  # 两处子串撞车均不构成词边界命中
    ],
)
def test_ctp2_parse_word_boundary_substring_no_misclassify(tmp_path, raw):
    # R-CTP2-01：按词边界取最左命中，子串撞车文本不误判——无枚举词命中 →
    # other + classify_failed（回落通用 prompt，D5 不追加调用）。
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _SequencedVisionLLM(classify_sequence=[raw])
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform(
        [chunk], trace=trace
    )
    assert out[0].metadata["image_types"] == {"img_0": "other"}
    assert "has_unprocessed_images" not in out[0].metadata
    assert len(llm.calls) == 2  # 判型 + 描述各 1 次
    details = trace.get_stage("transform")["details"]
    assert details["classify_failed"] == 1
    assert details["image_types"] == {"other": 1}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("This is a chart.", "chart"),  # 独立单词仍正常命中
        ("it is a table", "table"),
        ("a diagram and a table", "diagram"),  # 词边界最左命中
    ],
)
def test_ctp2_parse_word_boundary_standalone_words_still_match(tmp_path, raw, expected):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _SequencedVisionLLM(classify_sequence=[raw])
    out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform([chunk])
    assert out[0].metadata["image_types"] == {"img_0": expected}


def test_ctp2_unparseable_response_falls_back_to_other_and_counts_failed(tmp_path):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _SequencedVisionLLM(classify_sequence=["这是一张图片，很好看。"])
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform(
        [chunk], trace=trace
    )
    # 不可解析 → other + classify_failed；描述照常进行（D5 不追加第三次调用）
    assert out[0].metadata["image_types"] == {"img_0": "other"}
    assert out[0].metadata["image_captions"] == {"img_0": "通用描述。"}
    assert "has_unprocessed_images" not in out[0].metadata
    assert len(llm.calls) == 2  # 判型 + 描述各 1 次
    details = trace.get_stage("transform")["details"]
    assert details["classify_failed"] == 1
    assert details["image_types"] == {"other": 1}


def test_ctp2_unparseable_response_content_not_logged(tmp_path, caplog):
    # R-CTP2-02：不可解析的 Vision 响应源自文档图片内容，不得整段写入日志，
    # 只记 path 与响应长度。
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _SequencedVisionLLM(
        classify_sequence=["文档表格截图内容 SECRET-DOC-TEXT，很好看。"]
    )
    with caplog.at_level("WARNING", logger="switchyard.ingestion.image_captioner"):
        ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform([chunk])
    assert "SECRET-DOC-TEXT" not in caplog.text
    assert "unparseable" in caplog.text  # 降级告警仍在（含 path 与长度）


def test_ctp2_classify_exception_and_empty_fall_back_to_other(tmp_path):
    for classify_sequence in ([RuntimeError("vision down")], ["   "]):
        chunk = _ta_chunk(tmp_path, {"img_0": 0})
        llm = _SequencedVisionLLM(classify_sequence=list(classify_sequence))
        out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform([chunk])
        assert out[0].metadata["image_types"] == {"img_0": "other"}
        assert out[0].metadata["image_captions"] == {"img_0": "通用描述。"}


def test_ctp2_explicit_other_response_not_counted_failed(tmp_path):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _MockVisionLLM(classify_type="other")
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert details["classify_failed"] == 0  # 模型自述 other 属成功解析
    assert details["image_types"] == {"other": 1}


def test_ctp2_same_content_classified_once_across_chunks(tmp_path):
    same_bytes = b"\x89PNG\r\n\x1a\nsame"
    chunk_a = _ta_chunk(tmp_path, {"img_a": 0}, chunk_index=0)
    chunk_a.metadata["images"][0].pop("page")
    chunk_a.metadata["images"][0]["path"] = str(tmp_path / "a.png")
    (tmp_path / "a.png").write_bytes(same_bytes)
    chunk_b = _ta_chunk(tmp_path, {"img_b": 0}, chunk_index=1)
    chunk_b.metadata["images"][0].pop("page")
    chunk_b.metadata["images"][0]["path"] = str(tmp_path / "b.png")
    (tmp_path / "b.png").write_bytes(same_bytes)
    llm = _SequencedVisionLLM(classify_sequence=["table"], caption="同图描述。")
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform(
        [chunk_a, chunk_b], trace=trace
    )
    # 判型只调 1 次、描述只调 1 次（caption 缓存命中时类型一并复用）
    assert len(llm.calls) == 2
    assert out[0].metadata["image_types"] == {"img_a": "table"}
    assert out[1].metadata["image_types"] == {"img_b": "table"}
    details = trace.get_stage("transform")["details"]
    assert details["classifications_deduped"] == 1
    assert details["image_types"] == {"table": 2}
    assert details["images_deduped"] == 1


def test_ctp2_failed_classification_cached_as_other_for_duplicate(tmp_path):
    # R-CTP3-01 统一缓存口径：判型失败回落的 other 同样写入 type_cache——
    # 同内容第二张图不再重试判型（一次 transform 内判型最多一次），且复用图
    # 的 metadata 类型（other）与已按通用 prompt 生成的描述一致，不会出现
    # 「描述是通用 prompt 产出、类型却标成专用类」的不一致。
    same_bytes = b"\x89PNG\r\n\x1a\nsame"
    chunk_a = _ta_chunk(tmp_path, {"img_a": 0}, chunk_index=0)
    chunk_b = _ta_chunk(tmp_path, {"img_b": 0}, chunk_index=1)
    for chunk in (chunk_a, chunk_b):
        img = chunk.metadata["images"][0]
        img.pop("page")
        img["path"] = str(tmp_path / f"{img['id']}.png")
        (tmp_path / f"{img['id']}.png").write_bytes(same_bytes)
    llm = _SequencedVisionLLM(
        classify_sequence=[RuntimeError("boom")], caption="同图描述。"
    )
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform(
        [chunk_a, chunk_b], trace=trace
    )
    # 判型只调 1 次（失败结果也缓存），描述也只调 1 次（caption 缓存复用）。
    assert len([c for c in llm.calls if "max_tokens" in c[2]]) == 1
    assert out[0].metadata["image_types"] == {"img_a": "other"}
    assert out[1].metadata["image_types"] == {"img_b": "other"}
    assert out[0].metadata["image_captions"] == {"img_a": "同图描述。"}
    assert out[1].metadata["image_captions"] == {"img_b": "同图描述。"}
    assert "has_unprocessed_images" not in out[0].metadata
    details = trace.get_stage("transform")["details"]
    assert details["classify_failed"] == 1
    assert details["classifications_deduped"] == 1
    assert details["image_types"] == {"other": 2}
    assert details["images_deduped"] == 1


def test_ctp2_ocr_skipped_image_not_classified_and_not_in_image_types(tmp_path):
    # img_on_ocr 在第 0 页（ocr_pages 1-based [1]）→ 判型与描述都不调用；
    # img_normal 照常判型。
    chunk = _ta_chunk(
        tmp_path, {"img_on_ocr": 0, "img_normal": 2}, ocr_pages=[1]
    )
    llm = _MockVisionLLM(classify_type="chart")
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform(
        [chunk], trace=trace
    )
    assert len(llm.calls) == 2  # 只有 img_normal 的判型 + 描述
    assert llm.calls[0][1].endswith("img_normal.png")
    assert out[0].metadata["image_types"] == {"img_normal": "chart"}
    details = trace.get_stage("transform")["details"]
    assert details["images_skipped_ocr"] == 1
    assert details["image_types"] == {"chart": 1}


def test_ctp2_missing_path_image_not_in_image_types(tmp_path):
    chunk = _ta_chunk(
        tmp_path, {"img_a": 0, "img_missing": 1}, missing={"img_missing"}
    )
    llm = _MockVisionLLM(classify_type="table")
    out = ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform([chunk])
    assert out[0].metadata["image_types"] == {"img_a": "table"}
    assert out[0].metadata["has_unprocessed_images"] is True


def test_ctp2_trace_new_keys_absent_when_type_aware_disabled(tmp_path):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _MockVisionLLM()  # 不设判型：若被判型调用会返回 "other" 且计数可见
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(
        _enabled_settings(tmp_path), vision_llm=llm
    ).transform([chunk], trace=trace)
    # 不判型：每图只有 1 次描述调用
    assert len(llm.calls) == 1
    assert "max_tokens" not in llm.calls[0][2]
    assert "image_types" not in out[0].metadata
    details = trace.get_stage("transform")["details"]
    assert "image_types" not in details
    assert "classifications_deduped" not in details
    assert "classify_failed" not in details
    assert details["images_captioned"] == 1


def test_ctp2_captioner_disabled_no_classify_no_image_types(tmp_path):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _MockVisionLLM(classify_type="table")
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(
        _load_settings(tmp_path, "\ningestion:\n  image_captioner:\n    enabled: false\n"),
        vision_llm=llm,
    ).transform([chunk], trace=trace)
    assert llm.calls == []
    assert "image_types" not in out[0].metadata
    details = trace.get_stage("transform")["details"]
    assert "image_types" not in details
    assert "classify_failed" not in details


def test_ctp2_trace_keys_absent_when_captioner_disabled_even_type_aware_on(tmp_path):
    # R-CTP3-03：Captioner 关闭（即使 type_aware 开启）走降级早退、未判型，
    # trace 不追加判型空键（§3.4「Captioner 关闭：现有降级路径，不判型」）。
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _MockVisionLLM(classify_type="table")
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(
        _load_settings(
            tmp_path,
            "\ningestion:\n  image_captioner:\n    enabled: false\n"
            "    type_aware_prompts:\n      enabled: true\n",
        ),
        vision_llm=llm,
    ).transform([chunk], trace=trace)
    assert llm.calls == []
    assert "image_types" not in out[0].metadata
    details = trace.get_stage("transform")["details"]
    assert "image_types" not in details
    assert "classifications_deduped" not in details
    assert "classify_failed" not in details


def test_ctp2_trace_keys_absent_when_vision_factory_fails_even_type_aware_on(
    tmp_path, monkeypatch
):
    # R-CTP3-03：Vision 工厂创建失败走降级早退、未判型，trace 不追加判型空键。
    from ingestion.transform import image_captioner as ic_module

    def boom(settings, **kwargs):
        raise RuntimeError("no vision provider")

    monkeypatch.setattr(ic_module.LLMFactory, "create_vision_llm", staticmethod(boom))
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_ta_settings(tmp_path)).transform([chunk], trace=trace)
    assert out[0].metadata["has_unprocessed_images"] is True
    assert "image_types" not in out[0].metadata
    details = trace.get_stage("transform")["details"]
    assert "image_types" not in details
    assert "classifications_deduped" not in details
    assert "classify_failed" not in details
    assert details["enabled"] is True  # 既有键语义不变


def test_ctp2_trace_new_keys_present_and_existing_keys_unchanged(tmp_path):
    chunk = _ta_chunk(tmp_path, {"img_0": 0})
    llm = _MockVisionLLM(classify_type="diagram")
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_ta_settings(tmp_path), vision_llm=llm).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert details["image_types"] == {"diagram": 1}
    assert details["classifications_deduped"] == 0
    assert details["classify_failed"] == 0
    # 既有键语义不变（§3.5）
    assert details["images_captioned"] == 1
    assert details["images_degraded"] == 0
    assert details["images_deduped"] == 0
    assert details["images_skipped_ocr"] == 0
    assert details["enabled"] is True
