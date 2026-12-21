"""有据回答生成器（WC5.4）。

输入检索结果（``RetrievalResult`` 列表），构造带编号的上下文并要求模型以 ``[n]``
标注引用，经 ``BaseLLM.chat_stream`` 流式产出答案。

设计要点：
- 上下文编号直接取自 ``CitationGenerator`` 生成的 ``Citation.id``：编号与引用列表
  同源同序，``[n]`` 必能对应 ``sources`` 帧里的第 n 条引用。
- ``max_context_chunks`` 截断发生在编号之前；调用方应对 :meth:`select` 的返回值
  生成 citations，才能保证与上下文一致。
- 空检索短路：不调 LLM，直接产出固定「未命中」文案（与 MCP 路径同一文案）。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterator, Sequence

from core.chat.prompts import PROMPT_ANSWER, load_prompt
from core.response.citation_generator import Citation, CitationGenerator
from core.response.response_builder import EMPTY_RESULT_MESSAGE
from core.types import RetrievalResult
from libs.llm.base_llm import BaseLLM, ChatMessage

if TYPE_CHECKING:
    from core.trace.token_usage import TokenUsage

__all__ = ["AnswerGenerator", "NOT_FOUND_MESSAGE"]

#: 检索为空时的固定回复（与 ``ResponseBuilder`` 的无命中文案一致）。
NOT_FOUND_MESSAGE = EMPTY_RESULT_MESSAGE

_CONTEXT_PLACEHOLDER = "{context}"


class AnswerGenerator:
    """基于检索结果流式生成带 ``[n]`` 引用的回答。

    Args:
        llm: 提供 ``chat_stream`` 的 LLM 后端。
        max_context_chunks: 送入上下文的 chunk 上限（取检索结果前 N 条）。
        prompt_template: 系统 prompt 模板（含 ``{context}`` 占位符）；缺省读取
            ``config/prompts/chat_answer.txt``。
        citation_generator: 引用生成器（可注入，缺省 ``CitationGenerator``）。
    """

    def __init__(
        self,
        llm: BaseLLM,
        *,
        max_context_chunks: int = 8,
        prompt_template: str | None = None,
        citation_generator: CitationGenerator | None = None,
    ) -> None:
        if isinstance(max_context_chunks, bool) or not isinstance(max_context_chunks, int) or max_context_chunks < 1:
            raise ValueError(f"max_context_chunks must be a positive integer, got {max_context_chunks!r}")
        self._llm = llm
        self._max_context_chunks = max_context_chunks
        self._prompt_template = prompt_template if prompt_template is not None else load_prompt(PROMPT_ANSWER)
        self._citation_generator = citation_generator or CitationGenerator()
        #: 最近一次 :meth:`generate` 的归一 token 用量（TUS4；每次调用前重置为
        #: ``None``，LLM 失败或空检索短路时保持 ``None``）。流式 :meth:`stream`
        #: 不写此状态（生产 Chat 走流式路径，用量由调用方从终帧取）。
        self.last_usage: TokenUsage | None = None

    def select(self, results: Sequence[RetrievalResult]) -> list[RetrievalResult]:
        """应用 ``max_context_chunks`` 截断，返回实际进入上下文（也应进入引用）的结果。"""
        if not isinstance(results, (list, tuple)):
            raise TypeError(f"results must be a list of RetrievalResult, got {type(results).__name__}")
        return list(results[: self._max_context_chunks])

    def citations(self, results: Sequence[RetrievalResult]) -> list[Citation]:
        """对截断后的结果生成引用，id 与 :meth:`build_context` 的编号一致。"""
        return self._citation_generator.generate(self.select(results))

    def build_context(self, results: Sequence[RetrievalResult]) -> str:
        """渲染带编号上下文：``[id] source[, p.N][ · <section>][ · L<start>–<end>]`` + 原文。

        ``section`` / 行号是 longdoc 路径新增可选位置头
        （PAGEINDEX_TREE_RETRIEVAL_SPEC PI5）：二者缺失时输出与现状逐字节一致。
        """
        blocks: list[str] = []
        for citation in self.citations(results):
            location = f", p.{citation.page}" if citation.page is not None else ""
            if citation.section:
                location += f" · {citation.section}"
            if citation.line_start is not None:
                if citation.line_end is not None and citation.line_end != citation.line_start:
                    location += f" · L{citation.line_start}–{citation.line_end}"
                else:
                    location += f" · L{citation.line_start}"
            blocks.append(f"[{citation.id}] {citation.source}{location}\n{citation.text.strip()}")
        return "\n\n".join(blocks)

    def build_messages(
        self,
        question: str,
        results: Sequence[RetrievalResult],
        *,
        history: Sequence[ChatMessage] = (),
    ) -> list[ChatMessage]:
        """组装 LLM 消息：system(prompt+上下文) + 历史 + 当前问题。"""
        # 用 replace 而非 format：模板或检索原文里的花括号不应被当作占位符。
        system = self._prompt_template.replace(_CONTEXT_PLACEHOLDER, self.build_context(results))
        return [ChatMessage("system", system), *history, ChatMessage("user", question)]

    def stream(
        self,
        question: str,
        results: Sequence[RetrievalResult],
        *,
        history: Sequence[ChatMessage] = (),
        trace: Any | None = None,
        **llm_kwargs: Any,
    ) -> Iterator[str]:
        """流式产出答案增量；检索为空时只产出 :data:`NOT_FOUND_MESSAGE` 且不调用 LLM。

        Raises:
            ValueError: ``question`` 为空。
            TypeError: ``results`` 类型不符。
            LLMRequestError: 流式过程中 LLM 失败（透传，由 ChatEngine 分类）。
        """
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be a non-empty string")
        if not self.select(results):
            yield NOT_FOUND_MESSAGE
            return
        messages = self.build_messages(question, results, history=history)
        yield from self._llm.chat_stream(messages, trace=trace, **llm_kwargs)

    def generate(
        self,
        question: str,
        results: Sequence[RetrievalResult],
        *,
        history: Sequence[ChatMessage] = (),
        trace: Any | None = None,
        **llm_kwargs: Any,
    ) -> str:
        """同步生成完整答案（EV3，评估链路用）；语义与 :meth:`stream` 同源非流式版。

        检索为空时返回 :data:`NOT_FOUND_MESSAGE` 且不调用 LLM（空检索短路）；
        非空则复用 :meth:`build_messages` 组装消息后调 ``BaseLLM.chat()``，
        返回完整答案文本（保留 ``[n]`` 引用标记，与生产行为同源）。

        用量记录（TUS4）：``last_usage`` 在每次调用前重置为 ``None``；拿到
        ``ChatResponse`` 后取其 ``usage`` 经 :func:`normalize_usage` 归一。
        只增状态、不改返回值与请求行为。

        Raises:
            ValueError: ``question`` 为空。
            TypeError: ``results`` 类型不符。
            LLMRequestError: LLM 失败（透传）。
        """
        if not isinstance(question, str) or not question.strip():
            raise ValueError("question must be a non-empty string")
        # 延迟导入：``core.trace`` 包初始化会连带加载 ``observability.logger``，
        # 违反 core.chat 分层守卫（与 engine.py 同款守卫）。
        from core.trace.token_usage import normalize_usage

        self.last_usage = None
        if not self.select(results):
            return NOT_FOUND_MESSAGE
        messages = self.build_messages(question, results, history=history)
        response = self._llm.chat(messages, trace=trace, **llm_kwargs)
        self.last_usage = normalize_usage(getattr(response, "usage", None))
        return response.content
