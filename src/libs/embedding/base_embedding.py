"""Embedding 抽象基类（阶段 B2）。

定义全链路共用的 ``BaseEmbedding`` 接口，屏蔽不同 Embedding Provider
（OpenAI / Azure / Ollama）的认证与请求格式差异。

设计要点：
- ``embed(texts)`` 为统一批量入口，返回 ``list[list[float]]``。
- ``embed_with_usage(texts)`` 为带 token 用量取值路径的非抽象扩展（TUS1）：
  缺省实现委托 ``embed()`` 并返回 ``usage=None``，fake / 第三方实现零改动兼容；
  感知 provider usage 的实现覆盖它解析响应用量（TOKEN_USAGE_STATS_SPEC §3.3）。
- 预留 ``trace: TraceContext | None`` 参数（阶段 F 打点时使用，当前仅占位）。
- 不在此处做任何网络/IO 的"业务初始化"，仅定义契约。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Sequence

if TYPE_CHECKING:
    from core.trace.token_usage import TokenUsage

__all__ = ["BaseEmbedding", "EmbeddingResult"]


@dataclass
class EmbeddingResult:
    """一次 embedding 调用的结果：向量与可选的归一 token 用量（TUS1）。

    Attributes:
        vectors: 与输入等长的向量列表（与 ``embed()`` 返回值同一形态）。
        usage: 归一后的 token 用量（``core.trace.token_usage.TokenUsage`` 形态）；
            provider 未返回 usage 或实现未覆盖 ``embed_with_usage`` 时为 ``None``。
    """

    vectors: list[list[float]]
    usage: TokenUsage | None = None


class BaseEmbedding(ABC):
    """Embedding 抽象基类，所有 provider 实现需继承并实现 ``embed``。"""

    @property
    def dimension(self) -> int | None:
        """输出向量维度（若已知）。默认 ``None``，由子类按需覆盖。"""
        return None

    @abstractmethod
    def embed(
        self,
        texts: Sequence[str],
        *,
        trace: Any | None = None,
        **kwargs: Any,
    ) -> list[list[float]]:
        """对一批文本生成稠密向量。

        Args:
            texts: 待向量化的文本序列。
            trace: 可选的 ``TraceContext``，用于阶段 F 打点（当前占位）。
            **kwargs: provider 特定的扩展参数。

        Returns:
            与 ``texts`` 等长的向量列表，每个向量是 ``list[float]``。

        Raises:
            ValueError: 输入为空或包含非法项时。
        """
        raise NotImplementedError

    def embed_with_usage(
        self,
        texts: Sequence[str],
        *,
        trace: Any | None = None,
        **kwargs: Any,
    ) -> EmbeddingResult:
        """带 token 用量取值路径的批量向量化（非抽象，TUS1）。

        缺省实现委托 ``embed()`` 并返回 ``usage=None``：fake 与既有第三方实现
        无需改动即兼容。感知 provider usage 的真实实现覆盖本方法，解析响应
        usage 并经 ``core.trace.token_usage.normalize_usage`` 归一后返回；
        ``embed()`` 改为委托本方法取 ``vectors``，请求行为与返回值不变
        （调用方汇总语义见 TOKEN_USAGE_STATS_SPEC D1/D2/D6）。

        Args:
            texts: 待向量化的文本序列。
            trace: 可选的 ``TraceContext``（占位，与 ``embed`` 一致）。
            **kwargs: provider 特定的扩展参数（原样透传给 ``embed``）。

        Returns:
            :class:`EmbeddingResult`（``vectors`` 必有，``usage`` 可为 ``None``）。
        """
        return EmbeddingResult(vectors=self.embed(texts, trace=trace, **kwargs), usage=None)

    def embed_one(
        self,
        text: str,
        *,
        trace: Any | None = None,
        **kwargs: Any,
    ) -> list[float]:
        """便捷方法：对单条文本生成向量并返回单个向量。"""
        if not isinstance(text, str) or text == "":
            raise ValueError("embed_one requires a non-empty string")
        return self.embed([text], trace=trace, **kwargs)[0]
