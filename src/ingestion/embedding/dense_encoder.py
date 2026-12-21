"""DenseEncoder：chunk 文本批量稠密向量化（阶段 C8）。

将 ``chunks.text`` 依序送入 ``BaseEmbedding``（由 ``EmbeddingFactory``
按 ``settings.embedding.provider`` 创建，测试可注入 fake），返回与
chunks 等长、等维的向量列表，供 C12 ``VectorUpserter`` 写入向量库。

契约校验（fail-fast）：
- 向量数与 chunk 数一致；
- 每个向量非空且维度一致（与首个向量比对）。

不匹配时抛 ``DenseEncodingError``（上游 provider 契约被破坏，属于
需要暴露的 bug，而非可降级的运行时故障）。
"""

from __future__ import annotations

import time
from typing import Sequence

from core.settings import Settings
from core.trace.token_usage import UsageAccumulator
from core.trace.trace_context import TraceContext
from core.types import Chunk
from libs.embedding import BaseEmbedding, EmbeddingFactory
from observability.logger import get_logger

__all__ = ["DenseEncoder", "DenseEncodingError"]


class DenseEncodingError(RuntimeError):
    """Embedding 输出不符合契约（数量/维度不匹配）。"""


class DenseEncoder:
    """包装 ``BaseEmbedding`` 的 chunk 稠密编码器。"""

    def __init__(self, settings: Settings, embedding: BaseEmbedding | None = None) -> None:
        self._settings = settings
        self._logger = get_logger("switchyard.ingestion.dense_encoder")
        self._embedding = embedding if embedding is not None else EmbeddingFactory.create(settings)

    @property
    def dimension(self) -> int | None:
        """底层 embedding 的已知维度（未知返回 None）。"""
        return self._embedding.dimension

    def encode(
        self,
        chunks: Sequence[Chunk],
        *,
        trace: TraceContext | None = None,
    ) -> list[list[float]]:
        """对 chunks 文本批量生成稠密向量（顺序与 chunks 一致）。

        TUS3（TOKEN_USAGE_STATS_SPEC §3.3）：优先调 ``embed_with_usage`` 取
        向量与 usage（``embed`` 已委托它，请求行为不变；duck-type fake 经
        getattr 回退 ``embed``）；每批一次 ``encode`` = 每批一个阶段的现状
        不变，usage 按批记入本阶段的 ``token_usage``（无 usage 时只写
        calls / calls_with_usage 计数键，D6）。
        """
        if not chunks:
            return []
        started = time.perf_counter()
        texts = [chunk.text for chunk in chunks]
        # TUS3（TOKEN_USAGE_STATS_SPEC §3.3）：优先走 ``embed_with_usage`` 取
        # 向量与 usage。``embed_with_usage`` 是 BaseEmbedding 的非抽象方法，
        # 子类必有；测试 / 第三方注入的 duck-type fake 只实现 ``embed``，
        # 经 getattr 回退（对齐 OF1 ``load_with_progress`` 的兼容先例），
        # usage 记 None（D6：只写 calls 计数键）。
        embed_with_usage = getattr(self._embedding, "embed_with_usage", None)
        if embed_with_usage is not None:
            result = embed_with_usage(texts, trace=trace)
            vectors = result.vectors
            usage = result.usage
        else:
            vectors = self._embedding.embed(texts, trace=trace)
            usage = None
        self._validate(vectors, len(chunks))
        dimension = len(vectors[0])
        elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
        if trace is not None:
            details = {
                "chunks": len(chunks),
                "dimension": dimension,
                "elapsed_ms": elapsed_ms,
            }
            usage_acc = UsageAccumulator()
            usage_acc.add(usage)
            token_usage = usage_acc.to_details()
            if token_usage is not None:
                details["token_usage"] = token_usage
            trace.record_stage("embedding", method="dense_encoder", details=details)
        self._logger.info("dense encoded %d chunks (dim=%d, %.1fms)", len(chunks), dimension, elapsed_ms)
        return vectors

    @staticmethod
    def _validate(vectors: list[list[float]], expected: int) -> None:
        if len(vectors) != expected:
            raise DenseEncodingError(
                f"embedding returned {len(vectors)} vectors for {expected} chunks"
            )
        if not vectors or not vectors[0]:
            raise DenseEncodingError("embedding returned empty vector")
        dimension = len(vectors[0])
        for i, vector in enumerate(vectors):
            if len(vector) != dimension:
                raise DenseEncodingError(
                    f"inconsistent dimension at index {i}: "
                    f"expected {dimension}, got {len(vector)}"
                )
