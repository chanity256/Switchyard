"""OF2：ImageCaptioner 跳过 OCR 已回填页图片（OCR_FOLLOWUPS_SPEC §3.3，D3/D4）。

OCR 与 Captioner 同开时，扫描页整页图像已被 OCR 提取文字，不再调用 Vision
重复描述：``ingestion.image_captioner.skip_ocr_pages``（默认 true）且 chunk
``metadata["ocr_pages"]``（1-based）命中图片所在页（``ImageRef.page`` 为
0-based）时跳过，不计失败、不置 ``has_unprocessed_images``；trace 记
``images_skipped_ocr``。``ocr_pages`` 缺失或开关关闭时行为与基线相同。
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from core.settings import ConfigError, load_settings
from core.trace.trace_context import TraceContext
from core.types import Chunk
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


def _settings(tmp_path: Path, captioner_yaml: str = "    enabled: true\n") -> object:
    path = tmp_path / "settings.yaml"
    path.write_text(
        _VALID_YAML + "\ningestion:\n  image_captioner:\n" + captioner_yaml,
        encoding="utf-8",
    )
    return load_settings(path)


def _chunk_with_page_images(
    tmp_path: Path,
    page_of: dict[str, int],
    *,
    ocr_pages: list[int] | None = None,
) -> Chunk:
    """构造含多页图片的 chunk：``page_of`` 为 {image_id: 0-based page}。"""
    images = []
    refs = []
    placeholders = []
    for image_id, page in page_of.items():
        path = tmp_path / f"{image_id}.png"
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + image_id.encode() * 4)
        images.append({"id": image_id, "path": str(path), "page": page})
        refs.append(image_id)
        placeholders.append(f"[IMAGE: {image_id}]")
    metadata: dict = {
        "source_path": "docs/sample.pdf",
        "doc_type": "pdf",
        "images": images,
        "image_refs": refs,
    }
    if ocr_pages is not None:
        metadata["ocr_pages"] = list(ocr_pages)
    return Chunk(
        id="doc_0000_ab12cd34",
        text="正文。\n\n" + "\n\n".join(placeholders),
        metadata=metadata,
        start_offset=0,
        end_offset=100,
        source_ref="doc" + "0" * 61,
    )


class _MockVisionLLM(BaseVisionLLM):
    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[tuple[str, str]] = []

    def chat(self, messages, *, trace=None, **kwargs):
        raise AssertionError("ImageCaptioner should call chat_with_image")

    def chat_with_image(self, text, image, *, trace=None, **kwargs):
        self.calls.append((text, str(image)))
        return ChatResponse(content=self.responses.pop(0), model="mock-vision")


# ---------------------------------------------------------------------------
# OF2：跳过 OCR 回填页（D3 按页全部跳过）
# ---------------------------------------------------------------------------


def test_ocr_page_images_skip_vision(tmp_path):
    # 第 0、1 页（0-based）已被 OCR 回填（ocr_pages 1-based [1, 2]），第 3 页未回填。
    chunk = _chunk_with_page_images(
        tmp_path, {"img_p0": 0, "img_p1": 1, "img_p3": 3}, ocr_pages=[1, 2]
    )
    llm = _MockVisionLLM(responses=["第三页插图描述。"])
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_settings(tmp_path), vision_llm=llm).transform([chunk], trace=trace)

    # 只有未回填页的图片调 Vision；回填页图片零调用。
    assert len(llm.calls) == 1
    assert out[0].metadata["image_captions"] == {"img_p3": "第三页插图描述。"}
    # 跳过不计失败：无降级标记。
    assert "has_unprocessed_images" not in out[0].metadata
    # 被跳过图片的占位符与登记保持不变。
    assert "[IMAGE: img_p0]" in out[0].text
    assert "[图片描述:" not in out[0].text.split("[IMAGE: img_p0]")[1].split("[IMAGE:")[0]
    assert {img["id"] for img in out[0].metadata["images"]} == {"img_p0", "img_p1", "img_p3"}
    assert out[0].metadata["image_refs"] == ["img_p0", "img_p1", "img_p3"]
    stage = trace.get_stage("transform")
    assert stage is not None
    assert stage["details"]["images_skipped_ocr"] == 2
    assert stage["details"]["images_captioned"] == 1
    assert stage["details"]["images_degraded"] == 0


def test_degraded_ocr_pages_still_captioned(tmp_path):
    # ocr_pages=[1]（1-based）= 0-based 第 0 页已回填 → 该页图片跳过；
    # 第 4 页 OCR 失败未回填（不在 ocr_pages）→ 图片照常交给 Vision。
    chunk = _chunk_with_page_images(tmp_path, {"img_p0": 0, "img_p4": 4}, ocr_pages=[1])
    llm = _MockVisionLLM(responses=["第 5 页描述。"])
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_settings(tmp_path), vision_llm=llm).transform([chunk], trace=trace)
    assert len(llm.calls) == 1
    assert llm.calls[0][1].endswith("img_p4.png")
    assert out[0].metadata["image_captions"] == {"img_p4": "第 5 页描述。"}
    assert "has_unprocessed_images" not in out[0].metadata
    stage = trace.get_stage("transform")
    assert stage is not None
    assert stage["details"]["images_skipped_ocr"] == 1


def test_skip_disabled_captions_all(tmp_path):
    chunk = _chunk_with_page_images(
        tmp_path, {"img_p0": 0, "img_p1": 1}, ocr_pages=[1, 2]
    )
    llm = _MockVisionLLM(responses=["甲。", "乙。"])
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(
        _settings(tmp_path, "    enabled: true\n    skip_ocr_pages: false\n"),
        vision_llm=llm,
    ).transform([chunk], trace=trace)
    assert len(llm.calls) == 2
    assert out[0].metadata["image_captions"] == {"img_p0": "甲。", "img_p1": "乙。"}
    stage = trace.get_stage("transform")
    assert stage is not None
    assert stage["details"]["images_skipped_ocr"] == 0


def test_no_ocr_pages_baseline_unchanged(tmp_path):
    # ocr_pages 缺失（OCR 未开 / 未触发 / 全部降级）：行为与基线相同。
    chunk = _chunk_with_page_images(tmp_path, {"img_p0": 0})
    llm = _MockVisionLLM(responses=["描述。"])
    trace = TraceContext(trace_type="ingestion")
    out = ImageCaptioner(_settings(tmp_path), vision_llm=llm).transform([chunk], trace=trace)
    assert len(llm.calls) == 1
    assert out[0].metadata["image_captions"] == {"img_p0": "描述。"}
    stage = trace.get_stage("transform")
    assert stage is not None
    assert stage["details"]["images_skipped_ocr"] == 0


def test_empty_ocr_pages_baseline_unchanged(tmp_path):
    chunk = _chunk_with_page_images(tmp_path, {"img_p0": 0}, ocr_pages=[])
    llm = _MockVisionLLM(responses=["描述。"])
    out = ImageCaptioner(_settings(tmp_path), vision_llm=llm).transform([chunk])
    assert len(llm.calls) == 1
    assert out[0].metadata["image_captions"] == {"img_p0": "描述。"}


# ---------------------------------------------------------------------------
# 配置：skip_ocr_pages 默认值 / 类型 fail-fast / 白名单（D4）
# ---------------------------------------------------------------------------


def test_config_skip_ocr_pages_defaults_true(tmp_path):
    settings = _settings(tmp_path)
    assert settings.ingestion.image_captioner.skip_ocr_pages is True


def test_config_skip_ocr_pages_explicit_false(tmp_path):
    settings = _settings(tmp_path, "    enabled: true\n    skip_ocr_pages: false\n")
    assert settings.ingestion.image_captioner.skip_ocr_pages is False


@pytest.mark.parametrize("bad", ["yes", 1])
def test_config_skip_ocr_pages_non_bool_fails_fast(tmp_path, bad):
    path = tmp_path / "settings.yaml"
    # 注：显式 null 经 _opt 约定视为缺失走默认值，故只测非 bool 真值。
    path.write_text(
        _VALID_YAML + f"\ningestion:\n  image_captioner:\n    enabled: true\n    skip_ocr_pages: {bad!r}\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="skip_ocr_pages"):
        load_settings(path)


def test_config_skip_ocr_pages_in_whitelist(tmp_path):
    # 新键进白名单后不再是 unknown key；其余未知键照旧拒绝。
    settings = _settings(tmp_path, "    enabled: true\n    skip_ocr_pages: true\n")
    assert settings.ingestion.image_captioner.skip_ocr_pages is True

    path = tmp_path / "settings.yaml"
    path.write_text(
        _VALID_YAML + "\ningestion:\n  image_captioner:\n    enabled: true\n    nope: 1\n",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="unknown keys"):
        load_settings(path)
