"""``ImageCaptioner`` 同内容去重测试（MRI3，MARKDOWN_REMOTE_IMAGE_SPEC §3.4）。

覆盖：同一次 ``transform`` 内相同字节内容的图片只调一次 Vision（跨 chunk
复用，各 image_id 仍各自写 metadata 与正文注入）；不同内容各调一次；
去重计数进 trace details。
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from core.settings import load_settings
from core.types import Chunk
from core.trace.trace_context import TraceContext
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


def _settings(tmp_path: Path):
    path = tmp_path / "settings.yaml"
    path.write_text(
        _VALID_YAML + "\ningestion:\n  image_captioner:\n    enabled: true\n",
        encoding="utf-8",
    )
    return load_settings(path)


def _image_chunk(
    tmp_path: Path,
    image_id: str,
    image_bytes: bytes,
    *,
    text: str | None = None,
    chunk_index: int = 0,
) -> Chunk:
    path = tmp_path / f"{image_id}.png"
    path.write_bytes(image_bytes)
    return Chunk(
        id=f"doc_000{chunk_index}_ab12cd34",
        text=text or f"chunk {chunk_index}。\n\n[IMAGE: {image_id}]",
        metadata={
            "source_path": "docs/sample.md",
            "doc_type": "markdown",
            "chunk_index": chunk_index,
            "images": [{"id": image_id, "path": str(path)}],
            "image_refs": [image_id],
        },
        start_offset=chunk_index * 10,
        end_offset=chunk_index * 10 + 100,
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


def test_same_content_across_chunks_calls_vision_once(tmp_path):
    same_bytes = b"\x89PNG\r\n\x1a\nsame"
    chunk_a = _image_chunk(tmp_path, "img_a", same_bytes, chunk_index=0)
    chunk_b = _image_chunk(tmp_path, "img_b", same_bytes, chunk_index=1)
    llm = _MockVisionLLM(responses=["同图描述。"])
    out = ImageCaptioner(_settings(tmp_path), vision_llm=llm).transform([chunk_a, chunk_b])
    assert len(llm.calls) == 1  # 同内容只调一次 Vision
    # 每个 image_id 仍各自写入 metadata 与正文注入
    assert out[0].metadata["image_captions"] == {"img_a": "同图描述。"}
    assert out[1].metadata["image_captions"] == {"img_b": "同图描述。"}
    assert "[IMAGE: img_a]\n[图片描述: 同图描述。]" in out[0].text
    assert "[IMAGE: img_b]\n[图片描述: 同图描述。]" in out[1].text


def test_same_content_within_chunk_calls_vision_once(tmp_path):
    same_bytes = b"\x89PNG\r\n\x1a\nsame"
    chunk = _image_chunk(tmp_path, "img_a", same_bytes, chunk_index=0)
    # 同 chunk 内两张内容相同的图
    path_b = tmp_path / "img_b.png"
    path_b.write_bytes(same_bytes)
    chunk.metadata["images"].append({"id": "img_b", "path": str(path_b)})
    chunk.metadata["image_refs"].append("img_b")
    chunk.text = "[IMAGE: img_a] 和 [IMAGE: img_b]"
    llm = _MockVisionLLM(responses=["同图描述。"])
    out = ImageCaptioner(_settings(tmp_path), vision_llm=llm).transform([chunk])[0]
    assert len(llm.calls) == 1
    assert out.metadata["image_captions"] == {"img_a": "同图描述。", "img_b": "同图描述。"}


def test_different_content_calls_vision_separately(tmp_path):
    chunk_a = _image_chunk(tmp_path, "img_a", b"\x89PNG\r\n\x1a\nAAA", chunk_index=0)
    chunk_b = _image_chunk(tmp_path, "img_b", b"\x89PNG\r\n\x1a\nBBB", chunk_index=1)
    llm = _MockVisionLLM(responses=["甲图描述。", "乙图描述。"])
    out = ImageCaptioner(_settings(tmp_path), vision_llm=llm).transform([chunk_a, chunk_b])
    assert len(llm.calls) == 2
    assert out[0].metadata["image_captions"] == {"img_a": "甲图描述。"}
    assert out[1].metadata["image_captions"] == {"img_b": "乙图描述。"}


def test_dedup_count_recorded_in_trace(tmp_path):
    same_bytes = b"\x89PNG\r\n\x1a\nsame"
    chunk_a = _image_chunk(tmp_path, "img_a", same_bytes, chunk_index=0)
    chunk_b = _image_chunk(tmp_path, "img_b", same_bytes, chunk_index=1)
    llm = _MockVisionLLM(responses=["同图描述。"])
    trace = TraceContext(trace_type="ingestion")
    ImageCaptioner(_settings(tmp_path), vision_llm=llm).transform([chunk_a, chunk_b], trace=trace)
    stage = trace.get_stage("transform")
    assert stage is not None
    assert stage["details"]["images_deduped"] == 1
    assert stage["details"]["images_captioned"] == 2
