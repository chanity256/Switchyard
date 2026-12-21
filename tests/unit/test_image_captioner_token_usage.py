"""``ImageCaptioner`` 的 token_usage 记录测试（TUS3，TOKEN_USAGE_STATS_SPEC §3.3）。

覆盖：判型与描述两次 ``chat_with_image`` 的 usage 累加进同一
``token_usage``，判型分量另写 ``classify_token_usage``（type_aware 开启且
确实发生判型调用时）；MRI3 去重 / OF2 跳过 / type_cache 命中不产生调用，
``calls`` 等于实际调用次数；Captioner 关闭或 Vision 不可用时 details 与
基线逐字节一致；调用异常（无响应）不计入 calls，拿到响应但不可解析照常
计入（§3.2 失败调用语义）。

不改既有 Captioner 测试文件的任何断言；fake Vision 手法与
``test_image_captioner_type_aware.py`` 一致（带 ``max_tokens`` 的是判型调用）。
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from core.settings import load_settings
from core.trace.trace_context import TraceContext
from core.types import Chunk
from ingestion.transform import image_captioner as ic_module
from ingestion.transform.image_captioner import ImageCaptioner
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

# 仅开启 type_aware（分型模板走构造参数注入）的配置行。
_TAP_ON_YAML = "    type_aware_prompts:\n      enabled: true\n"


def _load_settings(tmp_path: Path, ingestion_yaml: str = ""):
    path = Path(tmp_path) / "settings.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_VALID_YAML + ingestion_yaml, encoding="utf-8")
    return load_settings(path)


def _enabled_settings(tmp_path: Path, *, type_aware_yaml: str = ""):
    return _load_settings(
        tmp_path,
        "\ningestion:\n  image_captioner:\n    enabled: true\n" + type_aware_yaml,
    )


def _image_chunk(
    tmp_path: Path,
    image_id: str,
    image_bytes: bytes,
    *,
    chunk_index: int = 0,
    page: int | None = None,
    ocr_pages: list[int] | None = None,
) -> Chunk:
    path = tmp_path / f"{image_id}.png"
    path.write_bytes(image_bytes)
    image_entry: dict = {"id": image_id, "path": str(path)}
    if page is not None:
        image_entry["page"] = page
    metadata: dict = {
        "source_path": "docs/sample.md",
        "doc_type": "markdown",
        "chunk_index": chunk_index,
        "images": [image_entry],
        "image_refs": [image_id],
    }
    if ocr_pages is not None:
        metadata["ocr_pages"] = ocr_pages
    return Chunk(
        id=f"doc_{chunk_index:04d}_ab12cd34",
        text=f"chunk {chunk_index}。\n\n[IMAGE: {image_id}]",
        metadata=metadata,
        start_offset=chunk_index * 10,
        end_offset=chunk_index * 10 + 100,
        source_ref="doc" + "0" * 61,
    )


class _UsageVisionLLM(BaseVisionLLM):
    """按调用特征路由的 fake Vision：带 ``max_tokens`` = 判型，其余 = 描述。"""

    def __init__(
        self,
        *,
        caption: str = "图片描述。",
        caption_usage: dict | None = None,
        classify_type: str = "table",
        classify_raw: str | None = None,
        classify_usage: dict | None = None,
        classify_error: Exception | None = None,
        caption_error: Exception | None = None,
    ):
        self.caption = caption
        self.caption_usage = caption_usage
        self.classify_type = classify_type
        self.classify_raw = classify_raw
        self.classify_usage = classify_usage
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
            return ChatResponse(
                content=self.classify_raw if self.classify_raw is not None else self.classify_type,
                model="mock-vision",
                usage=self.classify_usage,
            )
        if self.caption_error is not None:
            raise self.caption_error
        return ChatResponse(content=self.caption, model="mock-vision", usage=self.caption_usage)


# 基线 details（Captioner 关闭 / Vision 不可用时的逐字节形态）。
_DISABLED_DETAILS = {
    "chunks_in": 1,
    "chunks_out": 1,
    "images_captioned": 0,
    "images_degraded": 1,
    "images_deduped": 0,
    "images_skipped_ocr": 0,
    "enabled": False,
}
_UNAVAILABLE_DETAILS = {
    "chunks_in": 1,
    "chunks_out": 1,
    "images_captioned": 0,
    "images_degraded": 1,
    "images_deduped": 0,
    "images_skipped_ocr": 0,
    "enabled": True,
}


def test_disabled_details_byte_identical(tmp_path):
    """Captioner 关闭：details 与基线逐字节一致，无 token_usage。"""
    chunk = _image_chunk(tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng")
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_load_settings(tmp_path), vision_llm=_UsageVisionLLM()).transform(
        [chunk], trace=trace
    )
    details = trace.get_stage("transform")["details"]
    assert details == _DISABLED_DETAILS
    assert "token_usage" not in details
    assert "classify_token_usage" not in details


def test_vision_unavailable_details_byte_identical(tmp_path, monkeypatch):
    """Vision 工厂创建失败（降级早退）：无调用，details 与基线逐字节一致。"""

    def _boom(settings, **kwargs):
        raise RuntimeError("no vision provider")

    monkeypatch.setattr(ic_module.LLMFactory, "create_vision_llm", staticmethod(_boom))
    chunk = _image_chunk(tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng")
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_enabled_settings(tmp_path)).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert details == _UNAVAILABLE_DETAILS
    assert "token_usage" not in details
    assert "classify_token_usage" not in details


def test_caption_usage_recorded_without_usage_only_calls(tmp_path):
    """fake 未返回 usage：只写 calls / calls_with_usage 两键（D6）。"""
    chunk = _image_chunk(tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng")
    llm = _UsageVisionLLM(caption_usage=None)
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert details["token_usage"] == {"calls": 1, "calls_with_usage": 0}
    assert "classify_token_usage" not in details  # type_aware 未开启
    assert len(llm.calls) == 1


def test_caption_usage_summed_into_token_usage(tmp_path):
    """描述调用 usage 进 token_usage；type_aware 关闭时无判型分量。"""
    chunk = _image_chunk(tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng")
    llm = _UsageVisionLLM(
        caption_usage={"prompt_tokens": 900, "completion_tokens": 1000, "total_tokens": 1900},
    )
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert details["token_usage"] == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 900,
        "completion_tokens": 1000,
        "total_tokens": 1900,
    }
    assert "classify_token_usage" not in details


def test_type_aware_classify_and_caption_both_counted(tmp_path):
    """type_aware 开启：判型 + 描述两次调用都计入，判型分量单独出键。"""
    chunk = _image_chunk(tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng")
    llm = _UsageVisionLLM(
        caption_usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        classify_usage={"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
    )
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
        vision_llm=llm,
        type_prompts={"table": _TABLE_TEMPLATE},
        classify_prompt="判型。",
    ).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert details["token_usage"] == {
        "calls": 2,
        "calls_with_usage": 2,
        "prompt_tokens": 110,
        "completion_tokens": 51,
        "total_tokens": 161,
    }
    assert details["classify_token_usage"] == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 10,
        "completion_tokens": 1,
        "total_tokens": 11,
    }
    assert len(llm.calls) == 2  # calls 等于实际调用次数


def test_mri3_dedup_counts_actual_calls(tmp_path):
    """MRI3 去重：同内容两图只调一次 Vision，calls == 1。"""
    same_bytes = b"\x89PNG\r\n\x1a\nsame"
    chunk_a = _image_chunk(tmp_path, "img_a", same_bytes, chunk_index=0)
    chunk_b = _image_chunk(tmp_path, "img_b", same_bytes, chunk_index=1)
    llm = _UsageVisionLLM(
        caption_usage={"prompt_tokens": 100, "total_tokens": 100},
    )
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform(
        [chunk_a, chunk_b], trace=trace
    )
    details = trace.get_stage("transform")["details"]
    assert len(llm.calls) == 1
    assert details["token_usage"] == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 100,
        "total_tokens": 100,
    }
    assert details["images_deduped"] == 1


def test_type_aware_dedup_type_cache_hit_no_classify_call(tmp_path):
    """type_cache 命中（同内容第二图）不判型：判型 calls == 1、描述 calls == 1。"""
    same_bytes = b"\x89PNG\r\n\x1a\nsame"
    chunk_a = _image_chunk(tmp_path, "img_a", same_bytes, chunk_index=0)
    chunk_b = _image_chunk(tmp_path, "img_b", same_bytes, chunk_index=1)
    llm = _UsageVisionLLM(
        caption_usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
        classify_usage={"prompt_tokens": 10, "total_tokens": 10},
    )
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
        vision_llm=llm,
        type_prompts={"table": _TABLE_TEMPLATE},
        classify_prompt="判型。",
    ).transform([chunk_a, chunk_b], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert len(llm.calls) == 2  # 判型 1 次 + 描述 1 次
    assert details["token_usage"] == {
        "calls": 2,
        "calls_with_usage": 2,
        "prompt_tokens": 110,
        "completion_tokens": 50,
        "total_tokens": 160,
    }
    assert details["classify_token_usage"]["calls"] == 1
    assert details["classifications_deduped"] == 1
    assert details["images_deduped"] == 1


def test_ocr_skip_no_calls_no_token_usage(tmp_path):
    """OF2 跳过（含判型也不调）：零调用，token_usage / classify_token_usage 均不出现。"""
    chunk = _image_chunk(
        tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng", page=0, ocr_pages=[1]
    )

    class _NoCallVision(BaseVisionLLM):
        def chat(self, messages, *, trace=None, **kwargs):
            raise AssertionError("should not call")

        def chat_with_image(self, text, image, *, trace=None, **kwargs):
            raise AssertionError("OCR-skipped image must not call Vision")

    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
        vision_llm=_NoCallVision(),
        type_prompts={"table": _TABLE_TEMPLATE},
        classify_prompt="判型。",
    ).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert details["images_skipped_ocr"] == 1
    assert "token_usage" not in details
    assert "classify_token_usage" not in details


def test_caption_exception_after_classify_not_counted(tmp_path):
    """描述调用异常（无响应）：不计入 calls；token_usage 只含判型分量。"""
    chunk = _image_chunk(tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng")
    llm = _UsageVisionLLM(
        caption_error=RuntimeError("vision 500"),
        classify_usage={"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
    )
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
        vision_llm=llm,
        type_prompts={"table": _TABLE_TEMPLATE},
        classify_prompt="判型。",
    ).transform([chunk], trace=trace)
    assert out[0].metadata["has_unprocessed_images"] is True
    details = trace.get_stage("transform")["details"]
    assert details["token_usage"] == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 10,
        "completion_tokens": 1,
        "total_tokens": 11,
    }
    assert details["classify_token_usage"] == details["token_usage"]


def test_classify_exception_not_counted(tmp_path):
    """判型调用异常（无响应）：判型分量不出键；描述调用照常计入。"""
    chunk = _image_chunk(tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng")
    llm = _UsageVisionLLM(
        classify_error=RuntimeError("vision 500"),
        caption_usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
    )
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
        vision_llm=llm,
        type_prompts={"table": _TABLE_TEMPLATE},
        classify_prompt="判型。",
    ).transform([chunk], trace=trace)
    assert out[0].metadata["image_types"] == {"img_0": "other"}  # D5 回落 other
    details = trace.get_stage("transform")["details"]
    assert details["classify_failed"] == 1
    assert "classify_token_usage" not in details  # 判型零次计入 → 不写键（D6）
    assert details["token_usage"] == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 100,
        "completion_tokens": 50,
        "total_tokens": 150,
    }


def test_classify_unparseable_response_still_counted(tmp_path):
    """判型响应不可解析（已拿到响应）：照常计入 calls 与判型分量。"""
    chunk = _image_chunk(tmp_path, "img_0", b"\x89PNG\r\n\x1a\npng")
    llm = _UsageVisionLLM(
        classify_raw="无法归类的内容",
        classify_usage={"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12},
        caption_usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
    )
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(
        _enabled_settings(tmp_path, type_aware_yaml=_TAP_ON_YAML),
        vision_llm=llm,
        type_prompts={"table": _TABLE_TEMPLATE},
        classify_prompt="判型。",
    ).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert details["classify_failed"] == 1
    assert details["classify_token_usage"] == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 10,
        "completion_tokens": 2,
        "total_tokens": 12,
    }
    assert details["token_usage"]["calls"] == 2
    assert details["token_usage"]["total_tokens"] == 162


def test_no_images_chunk_no_token_usage(tmp_path):
    """无图 chunk 原样透传：零调用，token_usage 不出现。"""
    chunk = Chunk(
        id="doc_0000_ab12cd34",
        text="纯文本 chunk。",
        metadata={"source_path": "a.md", "chunk_index": 0},
        start_offset=0,
        end_offset=10,
        source_ref="doc" + "0" * 61,
    )
    llm = _UsageVisionLLM(caption_usage={"prompt_tokens": 1, "total_tokens": 1})
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk], trace=trace)
    details = trace.get_stage("transform")["details"]
    assert "token_usage" not in details
    assert len(llm.calls) == 0


def test_transform_stage_count_unchanged(tmp_path):
    """R1：开启 token 统计不新增阶段，transform 阶段数与基线一致。"""
    same_bytes = b"\x89PNG\r\n\x1a\npng"
    chunk_a = _image_chunk(tmp_path, "img_a", same_bytes, chunk_index=0)
    chunk_b = _image_chunk(tmp_path, "img_b", same_bytes, chunk_index=1)
    llm = _UsageVisionLLM(caption_usage={"prompt_tokens": 1, "total_tokens": 1})
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform(
        [chunk_a, chunk_b], trace=trace
    )
    assert [stage["stage"] for stage in trace.stages] == ["transform"]
