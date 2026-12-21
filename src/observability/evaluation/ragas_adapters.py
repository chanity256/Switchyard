"""Ragas Judge 桥接适配层（EV 系列，EVALUATION_RAGAS_SPEC EV1）。

把项目可插拔的 ``BaseLLM`` / ``BaseEmbedding`` 桥接为 ``ragas`` 可接受的
Judge 对象（``BaseRagasLLM`` / ``BaseRagasEmbeddings``），使 RAGAS 评估复用
``settings.llm`` / ``settings.embedding`` 配置的同一套 provider 客户端
（D3-a 终裁），不引入 langchain provider 依赖、不重建第二套 HTTP 配置。

设计要点（接口契约经 EV0 探针实证，ragas 0.4.4）：
- **延迟导入**：模块顶层不导入 ``ragas``（未安装时可正常 import，工厂函数
  被调用时才抛带安装提示的 ``ImportError``），对齐 ``RagasEvaluator`` 的
  优雅降级语义与离线确定性测试纪律。
- **LLM 侧**：实现 ``BaseRagasLLM`` 的 ``generate_text`` / ``agenerate_text``
  / ``is_finished``；ragas 传入 ``PromptValue``（取 ``to_string()`` 纯文本），
  经 ``BaseLLM.chat()`` 生成，包装为 langchain ``LLMResult``（``Generation``
  列表）；``n > 1`` 时按次循环调用（诚实多次生成，不复制同一响应）。
- **Embeddings 侧**：实现 ``BaseRagasEmbeddings`` 的 langchain 风格四方法
  （``embed_documents`` / ``embed_query`` / ``aembed_*``），经
  ``BaseEmbedding.embed()`` / ``embed_one()`` 落地；异步方法经
  ``asyncio.to_thread`` 包装同步调用。
- **不泄露密钥**：异常信息只透传 provider 已有消息，不新增携带 API Key 的
  日志或错误文案。
"""

from __future__ import annotations

import asyncio
from typing import Any, Sequence

from core.trace.token_usage import UsageAccumulator, normalize_usage
from libs.embedding.base_embedding import BaseEmbedding
from libs.llm.base_llm import BaseLLM, ChatMessage

__all__ = [
    "RAGAS_INSTALL_HINT",
    "build_ragas_embeddings",
    "build_ragas_llm",
]

RAGAS_INSTALL_HINT = 'pip install -e ".[eval]"'


def _import_langchain_types() -> tuple[type, type]:
    """导入 langchain 的 ``LLMResult`` / ``Generation`` 类型。

    ``langchain-core`` 由项目主依赖 ``langchain-text-splitters`` 间接保证存在；
    不同版本的模块路径有差异（1.9.x 在 ``language_models.llms``，更早版本在
    ``language_models.llm_result``），按序回退。
    """
    try:
        from langchain_core.language_models.llms import LLMResult
    except ImportError:  # pragma: no cover - 旧版本路径
        from langchain_core.language_models.llm_result import LLMResult
    from langchain_core.outputs.generation import Generation

    return LLMResult, Generation


def _import_ragas_bases() -> tuple[type, type]:
    """延迟导入 ragas 的 ``BaseRagasLLM`` / ``BaseRagasEmbeddings`` 基类。

    Raises:
        ImportError: ragas 未安装，携带安装提示。
    """
    try:
        from ragas.embeddings.base import BaseRagasEmbeddings
        from ragas.llms.base import BaseRagasLLM
    except ImportError as exc:
        raise ImportError(
            f"ragas is not installed: {exc}. install it with `{RAGAS_INSTALL_HINT}` "
            "to bridge project LLM/Embedding backends as ragas judges."
        ) from exc
    return BaseRagasLLM, BaseRagasEmbeddings


def build_ragas_llm(llm: BaseLLM, usage_accumulator: UsageAccumulator | None = None) -> Any:
    """把项目 ``BaseLLM``（或任何满足 ``chat(messages, **kw) -> ChatResponse``
    契约的后端，含测试替身）桥接为 ragas ``BaseRagasLLM`` Judge。

    Args:
        llm: 项目 LLM 后端（经 ``LLMFactory`` 构造，携带 provider 配置）。
        usage_accumulator: 可选 token 用量累加器（TUS4，G4）：每次 ``chat()``
            后取 ``ChatResponse.usage`` 经 :func:`normalize_usage` 归一并
            ``add``（线程安全，供 ``agenerate_text`` 的 ``asyncio.to_thread``
            并发下累加）。缺省 ``None`` 时行为与基线完全一致。

    Returns:
        实现 ragas ``BaseRagasLLM`` 抽象方法的适配器实例。

    Raises:
        TypeError: ``llm`` 缺少可调用的 ``chat`` 方法。
        ImportError: ragas 未安装。
    """
    if not callable(getattr(llm, "chat", None)):
        raise TypeError(
            f"llm must be a BaseLLM-compatible backend with a callable chat(), "
            f"got {type(llm).__name__}"
        )

    BaseRagasLLM = _import_ragas_bases()[0]
    LLMResult, Generation = _import_langchain_types()

    class _LLMAdapter(BaseRagasLLM):  # type: ignore[misc, valid-type]
        """把 ``BaseLLM.chat()`` 适配为 ragas 同步/异步文本生成。"""

        def generate_text(
            self,
            prompt: Any,
            n: int = 1,
            temperature: float = 0.01,
            stop: list[str] | None = None,
            callbacks: Any = None,
        ) -> Any:
            text = prompt.to_string() if hasattr(prompt, "to_string") else str(prompt)
            count = max(1, int(n))
            generations = []
            for _ in range(count):
                response = llm.chat([ChatMessage("user", text)], temperature=temperature)
                accumulator = self._usage_accumulator
                if accumulator is not None:
                    accumulator.add(normalize_usage(getattr(response, "usage", None)))
                generations.append(Generation(text=response.content))
            return LLMResult(generations=[generations])

        async def agenerate_text(
            self,
            prompt: Any,
            n: int = 1,
            temperature: float | None = 0.01,
            stop: list[str] | None = None,
            callbacks: Any = None,
        ) -> Any:
            return await asyncio.to_thread(
                self.generate_text, prompt, n, temperature or 0.01, stop, callbacks
            )

        def is_finished(self, response: Any) -> bool:
            return True

        def set_usage_accumulator(self, accumulator: UsageAccumulator | None) -> None:
            """挂载/卸载用量累加器（TUS4；RagasEvaluator 每题新建后挂载）。"""
            self._usage_accumulator = accumulator

    adapter = _LLMAdapter()
    adapter._llm = llm  # type: ignore[attr-defined]  # 保留引用便于调试与测试断言。
    adapter._usage_accumulator = usage_accumulator  # type: ignore[attr-defined]
    return adapter


def build_ragas_embeddings(
    embedding: BaseEmbedding, usage_accumulator: UsageAccumulator | None = None
) -> Any:
    """把项目 ``BaseEmbedding``（或任何满足 ``embed(texts) -> list[list[float]]``
    契约的后端，含测试替身）桥接为 ragas ``BaseRagasEmbeddings``。

    Args:
        embedding: 项目 Embedding 后端（经 ``EmbeddingFactory`` 构造）。
        usage_accumulator: 可选 token 用量累加器（TUS4，G4）：优先走
            ``embed_with_usage`` 取 provider usage（TUS1 取值路径），归一后
            ``add``；后端未提供 ``embed_with_usage``（鸭子类型测试替身）时
            回退 ``embed`` / ``embed_one``，调用次数照常计数（D6）、无用量。
            缺省 ``None`` 时行为与基线完全一致。

    Returns:
        实现 ragas ``BaseRagasEmbeddings`` 四个抽象方法的适配器实例。

    Raises:
        TypeError: ``embedding`` 缺少可调用的 ``embed`` 方法。
        ImportError: ragas 未安装。
    """
    if not callable(getattr(embedding, "embed", None)):
        raise TypeError(
            f"embedding must be a BaseEmbedding-compatible backend with a callable embed(), "
            f"got {type(embedding).__name__}"
        )

    BaseRagasEmbeddingsBase = _import_ragas_bases()[1]

    def _embed_with_usage(texts: list[str]) -> tuple[list[list[float]], Any]:
        """批量向量化并取归一 usage；替身回退 ``embed``（调用计数不丢，D6）。"""
        embed_with_usage = getattr(embedding, "embed_with_usage", None)
        if callable(embed_with_usage):
            result = embed_with_usage(list(texts))
            return result.vectors, result.usage
        return embedding.embed(list(texts)), None

    class _EmbeddingsAdapter(BaseRagasEmbeddingsBase):  # type: ignore[misc, valid-type]
        """把 ``BaseEmbedding.embed()`` 适配为 ragas 同步/异步向量接口。"""

        def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
            vectors, usage = _embed_with_usage(list(texts))
            accumulator = self._usage_accumulator
            if accumulator is not None:
                accumulator.add(normalize_usage(usage))
            return vectors

        def embed_query(self, text: str) -> list[float]:
            embed_with_usage = getattr(embedding, "embed_with_usage", None)
            if callable(embed_with_usage):
                result = embed_with_usage([text])
                if self._usage_accumulator is not None:
                    self._usage_accumulator.add(normalize_usage(result.usage))
                return result.vectors[0]
            # 鸭子类型替身回退：沿用既有 embed_one 调用路径（既有断言锁定）。
            # 计数在成功返回后进行——替身抛错时不计 calls（38 号 §3.2）。
            vectors = embedding.embed_one(text)
            if self._usage_accumulator is not None:
                self._usage_accumulator.add(None)
            return vectors

        async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
            return await asyncio.to_thread(self.embed_documents, texts)

        async def aembed_query(self, text: str) -> list[float]:
            return await asyncio.to_thread(self.embed_query, text)

        def set_usage_accumulator(self, accumulator: UsageAccumulator | None) -> None:
            """挂载/卸载用量累加器（TUS4；RagasEvaluator 每题新建后挂载）。"""
            self._usage_accumulator = accumulator

    adapter = _EmbeddingsAdapter()
    adapter._embedding = embedding  # type: ignore[attr-defined]  # 保留引用便于调试与测试断言。
    adapter._usage_accumulator = usage_accumulator  # type: ignore[attr-defined]
    return adapter
