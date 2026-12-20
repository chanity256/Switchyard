"""OF3：fallback 降级文件在 CLI 汇总与 Web UI 任务结果中单列（OCR_FOLLOWUPS_SPEC §3.4）。

- ``IngestionResult.ocr_fallback``：load 阶段 OCR 降级随结果透出（skip 恒 False）；
- CLI：``FileOutcome.ocr_fallback`` / ``IngestSummary.degraded`` / 逐文件行
  `` ocr=fallback`` / ``render_summary`` 条件单列块（零降级时输出逐字不变）；
- Web UI：``IngestionSummary.degraded`` / ``degraded_files``（``__str__`` 不变）。
"""

from __future__ import annotations

import zlib
from pathlib import Path

from core.settings import load_settings
from core.types import Document
from ingestion import IngestionPipeline
from libs.ocr.fake_backend import FakeOcrBackend
from libs.ocr.base_ocr import OcrUnavailableError
from libs.loader.pdf_loader import PdfLoader
from observability.dashboard.services.ingestion_service import IngestionService, IngestionSummary
from pypdf import PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from scripts.ingest import (
    FileOutcome,
    aggregate,
    render_summary,
)

# ---------------------------------------------------------------------------
# 构造工具
# ---------------------------------------------------------------------------


def _outcome(**overrides) -> FileOutcome:
    defaults = dict(path="docs/a.pdf", status="success", chunks=3, images=0, written=3)
    defaults.update(overrides)
    return FileOutcome(**defaults)


def _summary(outcomes, **kw):
    return aggregate("default", outcomes, **kw)


# ---------------------------------------------------------------------------
# IngestionResult / FileOutcome / IngestSummary 字段
# ---------------------------------------------------------------------------


def test_ingestion_result_to_dict_has_ocr_fallback():
    from ingestion.pipeline import IngestionResult

    result = IngestionResult(
        source_path="a.pdf", collection="c", doc_hash="h" * 64,
        status="success", ocr_fallback=True,
    )
    assert result.to_dict()["ocr_fallback"] is True
    # 默认 False（skip 路径不显式传值）。
    skipped = IngestionResult(
        source_path="a.pdf", collection="c", doc_hash="h" * 64, status="skipped"
    )
    assert skipped.ocr_fallback is False
    assert skipped.to_dict()["ocr_fallback"] is False


def test_file_outcome_from_result_carries_ocr_fallback():
    from ingestion.pipeline import IngestionResult

    result = IngestionResult(
        source_path="a.pdf", collection="c", doc_hash="h" * 64,
        status="success", chunks=2, ocr_fallback=True,
    )
    outcome = FileOutcome.from_result(result)
    assert outcome.ocr_fallback is True
    assert outcome.to_dict()["ocr_fallback"] is True
    # 失败路径恒 False。
    failed = FileOutcome.from_error("a.pdf", RuntimeError("boom"))
    assert failed.ocr_fallback is False


def test_aggregate_counts_degraded_only_success():
    summary = _summary([
        _outcome(path="a.pdf", ocr_fallback=True),
        _outcome(path="b.pdf", ocr_fallback=False),
        _outcome(path="c.pdf", status="skipped", ocr_fallback=False),
        _outcome(path="d.pdf", status="failed", error="x", ocr_fallback=True),
    ])
    assert summary.degraded == 1
    assert summary.to_dict()["degraded"] == 1


# ---------------------------------------------------------------------------
# render_summary：零降级逐字不变；有降级追加单列块
# ---------------------------------------------------------------------------


def test_render_summary_without_degraded_unchanged():
    summary = _summary([
        _outcome(path="a.pdf"),
        _outcome(path="b.pdf", status="skipped"),
        _outcome(path="c.pdf", status="failed", error="ValueError: boom"),
    ])
    text = render_summary(summary)
    assert "degraded" not in text
    assert "  failed files:" in text
    assert "    - c.pdf: ValueError: boom" in text


def test_render_summary_with_degraded_lists_files():
    summary = _summary([
        _outcome(path="a.pdf", ocr_fallback=True),
        _outcome(path="b.pdf"),
    ])
    text = render_summary(summary)
    assert (
        "  degraded: 1 (ocr fallback; start the ocr sidecar, "
        "then run --retry-degraded)" in text
    )
    assert "    - a.pdf" in text
    assert "    - b.pdf" not in text.split("degraded:")[1]


def test_per_file_success_line_marks_fallback(capsys):
    from scripts.ingest import run_ingest

    class _Pipeline:
        def run(self, path, *, collection=None, on_progress=None, force=False):
            from ingestion.pipeline import IngestionResult

            return IngestionResult(
                source_path=path, collection=collection or "default",
                doc_hash="h" * 64, status="success", chunks=1,
                ocr_fallback=True,
            )

    run_ingest(_Pipeline(), ["a.pdf"], collection="default", verbose=False)
    out = capsys.readouterr().out
    assert "success a.pdf" in out and " ocr=fallback" in out


# ---------------------------------------------------------------------------
# Web UI IngestionSummary（D6：只改后端字段，__str__ 不变）
# ---------------------------------------------------------------------------


def test_ingestion_service_counts_degraded(tmp_path):
    from ingestion.pipeline import IngestionResult

    class _Pipeline:
        def run(self, path, **kwargs):
            return IngestionResult(
                source_path=path, collection=kwargs.get("collection", "default"),
                doc_hash="h" * 64, status="success", chunks=1,
                ocr_fallback=Path(path).name == "degraded.pdf",
            )

    service = IngestionService(pipeline=_Pipeline())
    summary = service.ingest(
        [tmp_path / "ok.pdf", tmp_path / "degraded.pdf"], collection="default"
    )
    assert isinstance(summary, IngestionSummary)
    assert summary.degraded == 1
    assert summary.degraded_files == [str(tmp_path / "degraded.pdf")]
    # __str__ 文案不变。
    assert str(summary) == "2 files, chunks=2, images=0, failed=0"
    from api.routes.ingestion import summarize_ingestion

    payload = summarize_ingestion(summary)
    assert payload["degraded"] == 1
    assert payload["degraded_files"] == [str(tmp_path / "degraded.pdf")]


# ---------------------------------------------------------------------------
# Pipeline 端到端：OCR 降级 → IngestionResult.ocr_fallback True
# ---------------------------------------------------------------------------


def _add_scanned_page(writer: PdfWriter, width: int = 200, height: int = 200):
    page = writer.add_blank_page(width=width, height=height)
    img = DecodedStreamObject()
    img.set_data(zlib.compress(b"\x88" * (width * height)))
    img.update({
        NameObject("/Type"): NameObject("/XObject"),
        NameObject("/Subtype"): NameObject("/Image"),
        NameObject("/Width"): NumberObject(width),
        NameObject("/Height"): NumberObject(height),
        NameObject("/ColorSpace"): NameObject("/DeviceGray"),
        NameObject("/BitsPerComponent"): NumberObject(8),
        NameObject("/Filter"): NameObject("/FlateDecode"),
    })
    xobjects = DictionaryObject({NameObject("/Im0"): writer._add_object(img)})
    page[NameObject("/Resources")] = writer._add_object(DictionaryObject({
        NameObject("/XObject"): xobjects,
    }))
    content = DecodedStreamObject()
    content.set_data(f"q {width} 0 0 {height} 0 0 cm /Im0 Do Q".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(content)


_YAML = """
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
splitter:
  provider: recursive
  chunk_size: 90
  chunk_overlap: 10
ingestion:
  chunk_refiner:
    use_llm: false
  metadata_enricher:
    use_llm: false
  image_captioner:
    enabled: false
  batch_size: 2
"""


def _pipeline_with_ocr(tmp_path: Path, backend) -> IngestionPipeline:
    from ingestion.embedding import BatchProcessor, DenseEncoder, SparseEncoder
    from ingestion.storage import BM25Indexer, ImageStorage, VectorUpserter
    from libs.loader.file_integrity import SQLiteIntegrityChecker
    from libs.vector_store.base_vector_store import BaseVectorStore, QueryResult, VectorRecord

    class _Store(BaseVectorStore):
        def upsert(self, records, *, trace=None, **kwargs):
            return len(list(records))

        def query(self, vector, top_k=10, *, filters=None, trace=None, **kwargs):
            return []

        def get_by_ids(self, ids, *, trace=None, **kwargs):
            return []

        def delete_by_metadata(self, filters, *, trace=None, **kwargs):
            return 0

        def get_by_metadata(self, filters=None, *, trace=None, **kwargs):
            return []

        def get_collection_stats(self, *, trace=None, **kwargs):
            return {"name": "fake", "chunk_count": 0, "document_count": 0, "collections": []}

    settings_path = tmp_path / "settings.yaml"
    settings_path.write_text(_YAML, encoding="utf-8")
    settings = load_settings(settings_path)
    embedding = _HashEmbedding()
    return IngestionPipeline(
        settings,
        integrity_checker=SQLiteIntegrityChecker(db_path=tmp_path / "db" / "history.db"),
        loader=PdfLoader(
            images_root=str(tmp_path / "images"),
            engine="pypdf",
            ocr_backend=backend,
            ocr_config=_ocr_config(),
        ),
        dense_encoder=DenseEncoder(settings, embedding),
        sparse_encoder=SparseEncoder(settings),
        batch_processor=BatchProcessor(settings),
        bm25_indexer=BM25Indexer(settings, index_path=tmp_path / "db" / "bm25" / "index.json"),
        vector_upserter=VectorUpserter(settings, store=_Store()),
        image_storage=ImageStorage(
            images_root=str(tmp_path / "images"),
            db_path=str(tmp_path / "db" / "image_index.db"),
        ),
    )


def _ocr_config():
    from core.settings import IngestionOcrConfig

    return IngestionOcrConfig(enabled=True, backend="fake", base_url="http://127.0.0.1:1")


class _HashEmbedding:
    """最小确定性 embedding（dim=4，零网络）。"""

    @property
    def dimension(self) -> int:
        return 4

    def embed(self, texts, *, trace=None, **kwargs):
        return [
            [float(len(t) % 7) / 7.0, 0.5, 0.25, 0.125]
            for t in texts
        ]


def test_pipeline_result_ocr_fallback_true_on_degraded(tmp_path):
    from pypdf import PdfWriter

    pdf_path = tmp_path / "scan.pdf"
    writer = PdfWriter()
    _add_scanned_page(writer)
    with pdf_path.open("wb") as fh:
        writer.write(fh)

    # 全局不可用 → 全部触发页降级。
    pipeline = _pipeline_with_ocr(tmp_path, FakeOcrBackend(error=OcrUnavailableError("down")))
    result = pipeline.run(str(pdf_path), collection="default")
    assert result.status == "success"
    assert result.ocr_fallback is True

    # 全部成功 → False。第二次运行用独立子目录（独立历史库）：同一 tmp_path
    # 会命中 SHA256 跳过路径（skipped 恒 ocr_fallback=False），断言空转。
    second_root = tmp_path / "run2"
    second_root.mkdir()
    pipeline_ok = _pipeline_with_ocr(second_root, FakeOcrBackend(texts={0: "ocr text"}))
    result_ok = pipeline_ok.run(str(pdf_path), collection="default")
    assert result_ok.status == "success"
    assert result_ok.ocr_fallback is False
