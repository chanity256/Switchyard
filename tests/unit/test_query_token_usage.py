"""TUS2 编排层 token_usage 落位：rerank 阶段与 mode_routing 阶段（跨模块，全离线）。

覆盖：
- Reranker + LLMReranker 后端 → ``rerank.details.token_usage``（UsageAccumulator 形态）；
- cross-encoder 等非 LLM 后端（无 ``last_token_usage``）不写键；
- LLM 调用成功但 provider 未返回 usage → 只写 calls 两键（D6）；
- 后端异常回退 / 空候选路径不写键（失败的调用不计入）；
- TUR1：LLM 调用失败（无响应）的 internal fallback 不写键；已收到响应但解析失败照常计数；
- ChatEngine auto 轮次 → ``mode_routing.token_usage``（仅后端返回 usage 时，
  既有 ``input_tokens`` 键不变）。
"""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

import pytest

from core.chat.engine import ChatEngine
from core.chat.retriever import RETRIEVAL_HYBRID, ChatRetrievalResult, RoutingDecision
from core.chat.session_store import SessionStore
from core.query_engine.reranker import Reranker
from core.settings import ChatSettings, RerankConfig, load_settings
from core.trace.trace_context import TraceContext
from core.types import RetrievalResult
from libs.llm.base_llm import BaseLLM, ChatResponse
from libs.reranker.base_reranker import BaseReranker, RerankCandidate
from libs.reranker.llm_reranker import LLMReranker

_RERANK_PROMPT = "Query: {query}\nCandidates:\n{candidates}\nOutput ranked indices as JSON array."

_MINIMAL_YAML = dedent(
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


# --------------------------------------------------------------------------- fakes


class _UsageChatLLM(BaseLLM):
    """返回预设内容与 usage 的 mock（LLMReranker 直调 chat）。"""

    def __init__(self, response: str = "[1, 0]", *, usage=None, raise_exc: Exception | None = None):
        self._response = response
        self._usage = usage
        self._raise = raise_exc

    def chat(self, messages, *, trace=None, **kwargs):
        if self._raise is not None:
            raise self._raise
        return ChatResponse(content=self._response, model="mock", usage=self._usage)


class _PassthroughBackend(BaseReranker):
    """非 LLM 精排后端（无 last_token_usage 属性，等价 cross-encoder 侧视角）。"""

    def __init__(self):
        self.last_fallback = False

    def rerank(self, query, candidates, *, trace=None, **kwargs):
        return list(candidates)


class _ExplodingBackend(BaseReranker):
    def __init__(self):
        self.last_fallback = False

    def rerank(self, query, candidates, *, trace=None, **kwargs):
        raise RuntimeError("rerank backend down")


class _FakeRouter:
    backend_name = "fake"
    model = "fake-model"

    def __init__(self, decision: RoutingDecision, *, usage=None, input_tokens=None):
        self._decision = decision
        self.last_usage = usage
        self.last_input_tokens = input_tokens

    def decide(self, query: str, candidates: tuple[str, ...]) -> RoutingDecision:
        return self._decision


class _FakeLLM(BaseLLM):
    last_usage = None

    def chat(self, messages, *, trace=None, **kwargs):
        return ChatResponse(content="答案 [1]")

    def chat_stream(self, messages, *, trace=None, **kwargs):
        yield "答案 [1]"


class _FakeRetriever:
    def retrieve(self, query, *, collection=None, top_k=None, trace=None, on_log=None):
        rr = RetrievalResult(
            chunk_id="c1", score=0.9, text="文本 [1]",
            metadata={"source_path": "d.md", "page": 1},
        )
        return ChatRetrievalResult(results=[rr])


def _candidates():
    return [
        RerankCandidate(id="a", text="alpha", score=0.9, metadata={}),
        RerankCandidate(id="b", text="beta", score=0.8, metadata={}),
    ]


def _results():
    """Reranker.rerank 的输入是融合阶段的 RetrievalResult 列表。"""
    return [
        RetrievalResult(chunk_id="a", score=0.9, text="alpha", metadata={}),
        RetrievalResult(chunk_id="b", score=0.8, text="beta", metadata={}),
    ]


def _llm_reranker(
    usage=None, response: str = "[1, 0]", raise_exc: Exception | None = None
) -> LLMReranker:
    return LLMReranker(
        RerankConfig(backend="llm"), _UsageChatLLM(response, usage=usage, raise_exc=raise_exc),
        prompt_template=_RERANK_PROMPT,
    )


def _reranker(backend: BaseReranker, tmp_path: Path) -> Reranker:
    settings_path = tmp_path / "settings.yaml"
    settings_path.write_text(_MINIMAL_YAML, encoding="utf-8")
    return Reranker(load_settings(settings_path), backend=backend)


@pytest.fixture
def store(tmp_path):
    s = SessionStore(tmp_path / "chat.db")
    yield s
    s.close()


# --------------------------------------------------------------------------- rerank 阶段


def test_rerank_stage_records_token_usage(tmp_path):
    usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
    reranker = _reranker(_llm_reranker(usage=usage), tmp_path)
    trace = TraceContext()
    out = reranker.rerank("q", _results(), trace=trace)
    assert [r.chunk_id for r in out] == ["b", "a"]
    details = trace.get_stage("rerank")["details"]
    assert details["token_usage"] == {
        "calls": 1, "calls_with_usage": 1,
        "prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120,
    }
    assert reranker.last_fallback is False


def test_rerank_stage_counts_call_without_usage(tmp_path):
    """调用成功但 provider 未返回 usage：只写 calls / calls_with_usage（D6）。"""
    reranker = _reranker(_llm_reranker(usage=None), tmp_path)
    trace = TraceContext()
    reranker.rerank("q", _results(), trace=trace)
    details = trace.get_stage("rerank")["details"]
    assert details["token_usage"] == {"calls": 1, "calls_with_usage": 0}
    # 既有键与键序不变，token_usage 只追加在末尾
    assert list(details)[:5] == ["backend", "candidates", "returned", "fallback", "elapsed_ms"]


def test_rerank_stage_non_llm_backend_has_no_token_usage(tmp_path):
    """cross-encoder 等非 LLM 精排不写 token_usage（G1 边界）。"""
    reranker = _reranker(_PassthroughBackend(), tmp_path)
    trace = TraceContext()
    reranker.rerank("q", _results(), trace=trace)
    assert "token_usage" not in trace.get_stage("rerank")["details"]


def test_rerank_stage_backend_exception_has_no_token_usage(tmp_path):
    """后端异常回退路径：失败的调用不计入，不写 token_usage。"""
    reranker = _reranker(_ExplodingBackend(), tmp_path)
    trace = TraceContext()
    out = reranker.rerank("q", _results(), trace=trace)
    assert [r.chunk_id for r in out] == ["a", "b"]
    assert reranker.last_fallback is True
    assert "token_usage" not in trace.get_stage("rerank")["details"]


def test_rerank_stage_empty_candidates_has_no_token_usage(tmp_path):
    reranker = _reranker(_llm_reranker(usage={"prompt_tokens": 5}), tmp_path)
    trace = TraceContext()
    out = reranker.rerank("q", [], trace=trace)
    assert out == []
    details = trace.get_stage("rerank")["details"]
    assert "token_usage" not in details  # 空候选不发 LLM 调用，也不读残留状态
    assert details["candidates"] == 0 and details["returned"] == 0


# --- TUR1：internal fallback 的两种口径区分（38 号 §3.2）---------------------


def test_rerank_stage_llm_exception_internal_fallback_no_token_usage(tmp_path):
    """LLM 调用失败（无响应）的 internal fallback：不计 calls，不写 token_usage。"""
    reranker = _reranker(_llm_reranker(raise_exc=RuntimeError("llm down")), tmp_path)
    trace = TraceContext()
    out = reranker.rerank("q", _results(), trace=trace)
    assert [r.chunk_id for r in out] == ["a", "b"]  # 降级返回截断列表（原序），行为不变
    assert reranker.last_fallback is True
    details = trace.get_stage("rerank")["details"]
    assert "token_usage" not in details


def test_rerank_stage_parse_failure_counts_call(tmp_path):
    """已收到响应但解析失败：token 已花掉，calls 照常计数（38 号 §3.2）。"""
    usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
    reranker = _reranker(_llm_reranker(usage=usage, response="not a json array"), tmp_path)
    trace = TraceContext()
    out = reranker.rerank("q", _results(), trace=trace)
    assert [r.chunk_id for r in out] == ["a", "b"]  # 回退原序，行为不变
    assert reranker.last_fallback is True
    details = trace.get_stage("rerank")["details"]
    assert details["token_usage"] == {
        "calls": 1, "calls_with_usage": 1,
        "prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120,
    }


def test_rerank_stage_parse_failure_without_usage_counts_call(tmp_path):
    """解析失败且 provider 未返回 usage：仍计 calls，只出计数两键（D6）。"""
    reranker = _reranker(_llm_reranker(usage=None, response="not a json array"), tmp_path)
    trace = TraceContext()
    reranker.rerank("q", _results(), trace=trace)
    details = trace.get_stage("rerank")["details"]
    assert details["fallback"] is True
    assert details["token_usage"] == {"calls": 1, "calls_with_usage": 0}


# --------------------------------------------------------------------------- mode_routing 阶段


def _auto_harness(store, router) -> TraceContext:
    persisted: list[TraceContext] = []
    engine = ChatEngine(
        retrievers={"hybrid": _FakeRetriever(), "agentic_fast": _FakeRetriever()},
        llm=_FakeLLM(),
        session_store=store,
        settings=ChatSettings(),
        persist_trace=persisted.append,
        sleep=lambda _s: None,
        mode_router=router,
        auto_candidates=("hybrid", "agentic_fast"),
        auto_fallback=RETRIEVAL_HYBRID,
    )
    frames = list(engine.run_turn("什么是 RAG？", retrieval="auto"))
    assert frames[-1]["type"] == "result"
    return persisted[0]


def test_mode_routing_stage_records_token_usage(store):
    decision = RoutingDecision(mode="hybrid", confidence=0.9, probabilities={"hybrid": 0.9})
    router = _FakeRouter(
        decision,
        usage={"prompt_tokens": 200, "completion_tokens": 30, "total_tokens": 230},
        input_tokens=200,
    )
    trace = _auto_harness(store, router)
    stage = next(s for s in trace.stages if s["stage"] == "mode_routing")
    # TUS-INT：token_usage 为 UsageAccumulator 形态（单次调用 calls=1，§3.2 契约）
    assert stage["token_usage"] == {
        "calls": 1,
        "calls_with_usage": 1,
        "prompt_tokens": 200,
        "completion_tokens": 30,
        "total_tokens": 230,
    }
    assert stage["input_tokens"] == 200  # 既有键不变
    assert stage["decided"] == "hybrid" and stage["fallback_reason"] is None


def test_mode_routing_stage_no_token_usage_without_backend_usage(store):
    decision = RoutingDecision(mode="hybrid")
    router = _FakeRouter(decision, usage=None, input_tokens=None)
    trace = _auto_harness(store, router)
    stage = next(s for s in trace.stages if s["stage"] == "mode_routing")
    assert "token_usage" not in stage
    assert stage["input_tokens"] is None
