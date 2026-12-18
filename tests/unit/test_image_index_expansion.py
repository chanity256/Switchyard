"""``image_index`` 索引扩列（MRI6）单元测试。

D4 裁决「扩列」：``image_index`` 增 ``source_url`` / ``content_sha256`` 可空列，
``ALTER TABLE ... ADD COLUMN`` 幂等迁移，旧库平滑升级、旧行为 NULL，
``list_images`` / API ``ImageInfo`` 兼容；pipeline 从 ``ImageRef.position``
透传 ``source_url`` 并按落盘字节计算 ``content_sha256``。

纯离线：全部持久化落在 ``tmp_path``，pipeline 仅注入 fake（Loader / Embedding /
VectorStore），其余组件为真实实现。
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from textwrap import dedent

import pytest

from api.schemas.images import ImageInfo
from core.settings import load_settings
from core.types import Document, image_placeholder, make_image_id
from ingestion import IngestionPipeline
from ingestion.embedding import BatchProcessor, DenseEncoder, SparseEncoder
from ingestion.storage import BM25Indexer, ImageStorage, ImageStorageError, VectorUpserter
from libs.embedding.base_embedding import BaseEmbedding
from libs.loader.base_loader import BaseLoader
from libs.loader.file_integrity import SQLiteIntegrityChecker
from libs.vector_store.base_vector_store import BaseVectorStore, QueryResult, VectorRecord

# ---------------------------------------------------------------------------
# 存储层：新列 + 幂等迁移
# ---------------------------------------------------------------------------

_PNG = b"\x89PNG\r\n\x1a\nfake-image-bytes"


def _storage(tmp_path: Path) -> ImageStorage:
    return ImageStorage(
        images_root=str(tmp_path / "images"),
        db_path=str(tmp_path / "db" / "image_index.db"),
    )


def _columns(db_path: Path) -> set[str]:
    with sqlite3.connect(str(db_path)) as conn:
        return {row[1] for row in conn.execute("PRAGMA table_info(image_index)").fetchall()}


def _create_old_schema_db(db_path: Path) -> None:
    """构造 MRI6 前的旧 6 列库并插入一行（含文件）。"""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path)) as conn:
        conn.executescript(
            """
            CREATE TABLE image_index (
                image_id TEXT PRIMARY KEY,
                file_path TEXT NOT NULL,
                collection TEXT,
                doc_hash TEXT,
                page_num INTEGER,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX idx_collection ON image_index(collection);
            CREATE INDEX idx_doc_hash ON image_index(doc_hash);
            """
        )
        conn.execute(
            "INSERT INTO image_index (image_id, file_path, collection, doc_hash, page_num)"
            " VALUES ('legacy_0_0', '/tmp/legacy.png', 'c', 'h1', 0)"
        )


class TestSchemaExpansion:
    def test_fresh_db_has_expansion_columns(self, tmp_path: Path) -> None:
        storage = _storage(tmp_path)
        assert {"source_url", "content_sha256"} <= _columns(storage.db_path)

    def test_put_and_get_roundtrip_source_fields(self, tmp_path: Path) -> None:
        storage = _storage(tmp_path)
        record = storage.put(
            "h1_0_0",
            _PNG,
            collection="c",
            doc_hash="h1",
            source_url="https://cdn.example.com/a.png",
            content_sha256="ab" * 32,
        )
        assert record.source_url == "https://cdn.example.com/a.png"
        assert record.content_sha256 == "ab" * 32
        fetched = storage.get("h1_0_0")
        assert fetched is not None
        assert fetched.source_url == "https://cdn.example.com/a.png"
        assert fetched.content_sha256 == "ab" * 32
        assert fetched.to_dict()["source_url"] == "https://cdn.example.com/a.png"

    def test_put_without_fields_defaults_null(self, tmp_path: Path) -> None:
        storage = _storage(tmp_path)
        record = storage.put("h2_0_0", _PNG, collection="c")
        assert record.source_url is None
        assert record.content_sha256 is None

    @pytest.mark.parametrize("field", ["source_url", "content_sha256"])
    def test_put_rejects_non_string_fields(self, tmp_path: Path, field: str) -> None:
        storage = _storage(tmp_path)
        with pytest.raises(ImageStorageError, match=field):
            storage.put("h3_0_0", _PNG, collection="c", **{field: 123})  # type: ignore[arg-type]

    def test_old_schema_db_migrates_and_old_rows_null(self, tmp_path: Path) -> None:
        """旧 6 列库打开后自动补列，旧行为 NULL 且既有数据完好。"""
        db_path = tmp_path / "db" / "image_index.db"
        _create_old_schema_db(db_path)
        storage = ImageStorage(
            images_root=str(tmp_path / "images"),
            db_path=str(db_path),
        )
        assert {"source_url", "content_sha256"} <= _columns(db_path)
        record = storage.get("legacy_0_0")
        assert record is not None
        assert record.collection == "c"
        assert record.doc_hash == "h1"
        assert record.page_num == 0
        assert record.source_url is None
        assert record.content_sha256 is None

    def test_migration_idempotent_on_reopen(self, tmp_path: Path) -> None:
        db_path = tmp_path / "db" / "image_index.db"
        _create_old_schema_db(db_path)
        seen: list = []
        for _ in range(2):
            storage = ImageStorage(
                images_root=str(tmp_path / "images"),
                db_path=str(db_path),
            )
            storage.put("h1_0_0", _PNG, collection="c", source_url="https://x/a.png")
            seen.append(storage.get("h1_0_0"))
            storage.close()
        assert seen[0].source_url == "https://x/a.png"
        assert seen[-1].source_url == "https://x/a.png"

    def test_list_images_returns_new_fields(self, tmp_path: Path) -> None:
        storage = _storage(tmp_path)
        storage.put(
            "a_0_0", _PNG, collection="c1", source_url="https://x/1.png", content_sha256="cd" * 32
        )
        storage.put("b_0_0", _PNG, collection="c2")
        listed = {r.image_id: r for r in storage.list_images()}
        assert listed["a_0_0"].source_url == "https://x/1.png"
        assert listed["b_0_0"].source_url is None

    def test_reput_without_fields_overwrites_to_null(self, tmp_path: Path) -> None:
        """幂等覆盖按整行替换：不带新参数的重复 put 覆写为 NULL（docstring 契约）。"""
        storage = _storage(tmp_path)
        storage.put("h1_0_0", _PNG, collection="c", source_url="https://x/a.png")
        storage.put("h1_0_0", _PNG, collection="c")
        record = storage.get("h1_0_0")
        assert record is not None
        assert record.source_url is None

    def test_image_info_accepts_expanded_record(self) -> None:
        info = ImageInfo(
            image_id="h1_0_0",
            collection="c",
            source_url="https://x/a.png",
            content_sha256="ab" * 32,
        )
        assert info.source_url == "https://x/a.png"
        assert info.content_sha256 == "ab" * 32


# ---------------------------------------------------------------------------
# pipeline 透传：position.source_url + 字节 SHA256
# ---------------------------------------------------------------------------

_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00image-payload\x00" * 4
_SOURCE_URL = "https://cdn.example.com/notes/pic.png"

_YAML = dedent(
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
)


class FakeEmbedding(BaseEmbedding):
    """确定性哈希向量（无网络）。"""

    @property
    def dimension(self) -> int | None:
        return 8

    def embed(self, texts, *, trace=None, **kwargs):
        return [
            [
                round(int(hashlib.sha256(t.encode()).hexdigest()[:2], 16) / 255.0, 6)
                for _ in range(8)
            ]
            for t in texts
        ]


class FakeVectorStore(BaseVectorStore):
    """内存向量库：按 id 覆盖（幂等）。"""

    def __init__(self) -> None:
        self.records: dict[str, VectorRecord] = {}

    def upsert(self, records, *, trace=None, **kwargs) -> int:
        records = list(records)
        for record in records:
            self.records[record.id] = record
        return len(records)

    def query(self, vector, top_k=10, *, filters=None, trace=None, **kwargs):
        results = sorted(self.records.values(), key=lambda r: r.id)[:top_k]
        return [
            QueryResult(id=r.id, score=1.0, text=r.text, metadata=r.metadata) for r in results
        ]

    def get_by_ids(self, ids, *, trace=None, **kwargs):
        return [
            {"id": r.id, "text": r.text, "metadata": dict(r.metadata)}
            for r in (self.records.get(i) for i in dict.fromkeys(ids))
            if r is not None
        ]


class RemoteImageFakeLoader(BaseLoader):
    """产出带 position.source_url 的图片引用（远程图片同构形态）。"""

    def __init__(self, images_root: Path) -> None:
        self._images_root = images_root

    def load(self, path: str) -> Document:
        data = Path(path).read_bytes()
        doc_hash = hashlib.sha256(data).hexdigest()
        image_id = make_image_id(doc_hash, page=0, seq=0)
        image_dir = self._images_root / "loader_extract"
        image_dir.mkdir(parents=True, exist_ok=True)
        image_path = image_dir / f"{image_id}.png"
        image_path.write_bytes(_PNG_BYTES)
        return Document(
            id=doc_hash,
            text=f"Remote image note.\n\n{image_placeholder(image_id)}",
            metadata={
                "source_path": path,
                "doc_type": "fake",
                "sha256": doc_hash,
                "images": [
                    {
                        "id": image_id,
                        "path": str(image_path),
                        "page": 0,
                        "text_offset": 22,
                        "text_length": len(image_placeholder(image_id)),
                        "position": {"source_url": _SOURCE_URL, "remote": True},
                    }
                ],
            },
        )


def test_pipeline_persists_source_url_and_content_sha256(tmp_path: Path) -> None:
    """store 阶段透传 position.source_url，content_sha256 按落盘字节计算。"""
    settings_path = tmp_path / "settings.yaml"
    settings_path.write_text(_YAML, encoding="utf-8")
    settings = load_settings(settings_path)
    source = tmp_path / "sample.md"
    source.write_bytes(b"remote-image-source-bytes-v1")
    loader = RemoteImageFakeLoader(tmp_path)
    storage = ImageStorage(
        images_root=str(tmp_path / "images"),
        db_path=str(tmp_path / "db" / "image_index.db"),
    )
    pipeline = IngestionPipeline(
        settings,
        integrity_checker=SQLiteIntegrityChecker(db_path=tmp_path / "db" / "history.db"),
        loader=loader,
        dense_encoder=DenseEncoder(settings, FakeEmbedding()),
        sparse_encoder=SparseEncoder(settings),
        batch_processor=BatchProcessor(settings),
        bm25_indexer=BM25Indexer(settings, index_path=tmp_path / "db" / "bm25" / "index.json"),
        vector_upserter=VectorUpserter(settings, store=FakeVectorStore()),
        image_storage=storage,
    )

    result = pipeline.run(str(source), collection="a")
    assert result.status == "success"

    record = storage.get(make_image_id(result.doc_hash, 0, 0))
    assert record is not None
    assert record.source_url == _SOURCE_URL
    assert record.content_sha256 == hashlib.sha256(_PNG_BYTES).hexdigest()
