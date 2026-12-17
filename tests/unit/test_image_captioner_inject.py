"""``ingestion.transform.ImageCaptioner`` 描述注入正文测试（MRI4）。

覆盖 MARKDOWN_REMOTE_IMAGE_SPEC §3.5 / §4：
- 启用 + 注入：``[IMAGE: {id}]\\n[图片描述: {caption}]`` 进正文，metadata 契约不变。
- ``max_caption_chars`` 截断（正文用截断稿，metadata 存原文）。
- ``inject_into_text: false`` / Captioner 关闭：正文与基线逐字节一致。
- 部分失败只注入成功图；同 chunk 多图各注入各的；PDF 内嵌图同样注入。
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from core.settings import load_settings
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


def _settings(tmp_path: Path, ingestion_yaml: str = ""):
    path = Path(tmp_path) / "settings.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_VALID_YAML + ingestion_yaml, encoding="utf-8")
    return load_settings(path)


def _enabled_settings(tmp_path: Path, *, inject: bool = True, max_chars: int | None = None):
    lines = ["\ningestion:\n  image_captioner:\n    enabled: true"]
    lines.append(f"    inject_into_text: {'true' if inject else 'false'}")
    if max_chars is not None:
        lines.append(f"    max_caption_chars: {max_chars}")
    return _settings(tmp_path, "\n".join(lines) + "\n")


def _image_chunk(
    tmp_path: Path,
    *,
    image_ids: list[str] | None = None,
    doc_type: str = "markdown",
) -> Chunk:
    """构造含 1..n 张真实图片文件的 chunk（metadata.images/image_refs 齐全）。

    每张图字节内容不同（MRI3 起同内容图会按内容哈希复用 caption，只调
    一次 Vision；本夹具的「多图各自 caption」语义要求内容互异）。
    """
    ids = image_ids or ["img_0"]
    images = []
    for index, image_id in enumerate(ids):
        img_path = tmp_path / f"{image_id}.png"
        img_path.write_bytes(b"\x89PNG\r\n\x1a\nfakepng" + bytes([index]))
        # PDF 内嵌图形态：doc_type=pdf + page 字段；MD 形态：doc_type=markdown
        image = {"id": image_id, "path": str(img_path)}
        if doc_type == "pdf":
            image["page"] = 1
        images.append(image)
    placeholders = "\n\n".join(f"[IMAGE: {image_id}]" for image_id in ids)
    ext = "pdf" if doc_type == "pdf" else "md"
    return Chunk(
        id="doc_0000_ab12cd34",
        text=f"正文开始。\n\n{placeholders}\n\n后续内容。",
        metadata={
            "source_path": f"docs/sample.{ext}",
            "doc_type": doc_type,
            "chunk_index": 0,
            "images": images,
            "image_refs": list(ids),
        },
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


def test_injection_appends_caption_after_placeholder(tmp_path):
    llm = _MockVisionLLM(responses=["系统三层架构流程图。"])
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk])[0]
    assert "[IMAGE: img_0]\n[图片描述: 系统三层架构流程图。]" in out.text
    assert "后续内容。" in out.text  # 占位符之后的正文保留


def test_injection_keeps_metadata_and_offsets_unchanged(tmp_path):
    llm = _MockVisionLLM(responses=["架构图描述。"])
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk])[0]
    assert out.metadata["image_captions"] == {"img_0": "架构图描述。"}
    assert out.metadata["image_refs"] == ["img_0"]
    assert out.metadata["images"] == chunk.metadata["images"]
    assert "has_unprocessed_images" not in out.metadata
    assert out.id == chunk.id
    assert out.start_offset == chunk.start_offset
    assert out.end_offset == chunk.end_offset


def test_max_caption_chars_truncates_text_only(tmp_path):
    long_caption = "长" * 30
    llm = _MockVisionLLM(responses=[long_caption])
    out = ImageCaptioner(_enabled_settings(tmp_path, max_chars=10), vision_llm=llm).transform(
        [_image_chunk(tmp_path)]
    )[0]
    # 正文截断 + 省略号；metadata 存原文
    assert "[图片描述: " + "长" * 10 + "…]" in out.text
    assert "长" * 30 + "…]" not in out.text
    assert out.metadata["image_captions"] == {"img_0": long_caption}


def test_inject_false_keeps_text_byte_identical(tmp_path):
    llm = _MockVisionLLM(responses=["描述内容。"])
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(_enabled_settings(tmp_path, inject=False), vision_llm=llm).transform(
        [chunk]
    )[0]
    assert out.text == chunk.text
    assert out.metadata["image_captions"] == {"img_0": "描述内容。"}


def test_disabled_captioner_keeps_text_byte_identical(tmp_path):
    chunk = _image_chunk(tmp_path)
    out = ImageCaptioner(_settings(tmp_path)).transform([chunk])[0]
    assert out.text == chunk.text
    assert "image_captions" not in out.metadata


def test_partial_failure_injects_only_succeeded_images(tmp_path):
    llm = _MockVisionLLM(responses=["成功图的描述。", ""])  # 第二张空响应 → 降级
    chunk = _image_chunk(tmp_path, image_ids=["img_a", "img_b"])
    out = ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk])[0]
    assert "[IMAGE: img_a]\n[图片描述: 成功图的描述。]" in out.text
    assert "[IMAGE: img_b]" in out.text
    assert "[图片描述" not in out.text.split("[IMAGE: img_b]")[1].split("[IMAGE:")[0]
    assert out.metadata["has_unprocessed_images"] is True
    assert out.metadata["image_captions"] == {"img_a": "成功图的描述。"}


def test_multiple_images_each_get_own_caption(tmp_path):
    llm = _MockVisionLLM(responses=["第一张的描述。", "第二张的描述。"])
    chunk = _image_chunk(tmp_path, image_ids=["img_1", "img_2"])
    out = ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk])[0]
    assert "[IMAGE: img_1]\n[图片描述: 第一张的描述。]" in out.text
    assert "[IMAGE: img_2]\n[图片描述: 第二张的描述。]" in out.text
    assert out.metadata["image_captions"] == {
        "img_1": "第一张的描述。",
        "img_2": "第二张的描述。",
    }


def test_pdf_embedded_image_also_injected(tmp_path):
    """MRI4 跨格式生效：Captioner 全格式共用，PDF 内嵌图同样注入。"""
    llm = _MockVisionLLM(responses=["PDF 内页架构图描述。"])
    chunk = _image_chunk(tmp_path, doc_type="pdf")
    out = ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk])[0]
    assert "[IMAGE: img_0]\n[图片描述: PDF 内页架构图描述。]" in out.text
    assert out.metadata["image_captions"] == {"img_0": "PDF 内页架构图描述。"}


def test_caption_for_absent_placeholder_is_metadata_only(tmp_path):
    """caption 对应的占位符不在正文（异常形态）时正文不动、metadata 照写。"""
    llm = _MockVisionLLM(responses=["孤儿描述。"])
    chunk = _image_chunk(tmp_path)
    chunk.text = "正文没有占位符。"
    out = ImageCaptioner(_enabled_settings(tmp_path), vision_llm=llm).transform([chunk])[0]
    assert out.text == chunk.text
    assert out.metadata["image_captions"] == {"img_0": "孤儿描述。"}
