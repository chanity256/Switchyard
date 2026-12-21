"""TUS-INT 端到端：真实生产代码产出 trace → ``TraceService.stage_tokens`` 汇总。

四条链路（全部离线、零网络、零真实模型，fake 只替换 provider 边界）：

- ① Chat 一轮：真实 ChatEngine（auto 路由 + 相关性过滤 + 查询改写）+ 真实
  DenseRetriever（fake embedding 带 usage）→ 汇总含 llm 各阶段行与 embedding 行，
  ``chat_generation`` 只计一次（E4：生产链路 ``chat_stream`` 不传 trace）。
- ② 摄取一段：真实 ChunkRefiner / MetadataEnricher（use_llm 开）+ ImageCaptioner
  （type_aware 开）+ DenseEncoder → transform 各 method 行与 embedding 行正确，
  ``classify_token_usage`` 不被重复计入。
- ③ 历史形态：① 的真实 trace 只取 ``chat_generation``（kwargs 顶层 usage）+
  按生产者真实写法构造的 ``agentic_search`` details 汇总字段 → 可出汇总。
- ④ 经 API：① 的 trace 落盘后 ``GET /traces/{id}``，``token_summary`` 与 ① 一致。
"""

from __future__ import annotations

import json
from pathlib import Path
from textwrap import dedent
from typing import Any, Sequence

from fastapi.testclient import TestClient

from api.app import create_app
from api.deps import ServiceContainer
from core.chat.engine import ChatEngine
from core.chat.retriever import ChatRetrievalResult, RoutingDecision
from core.chat.session_store import SessionStore
from core.query_engine.dense_retriever import DenseRetriever
from core.settings import ApiSettings, ChatSettings, load_settings
from core.trace.token_usage import UsageAccumulator
from core.trace.trace_context import TraceContext
from core.types import Chunk
from ingestion.embedding.dense_encoder import DenseEncoder
from ingestion.transform.chunk_refiner import ChunkRefiner
from ingestion.transform.image_captioner import ImageCaptioner
from ingestion.transform.metadata_enricher import MetadataEnricher
from libs.embedding.base_embedding import BaseEmbedding, EmbeddingResult
from libs.llm import BaseVisionLLM
from libs.llm.base_llm import BaseLLM, ChatResponse
from libs.vector_store.base_vector_store import BaseVectorStore, QueryResult
from observability.dashboard.services.trace_service import TraceService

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

_TABLE_TEMPLATE = "表格专用模板：请描述行列结构与关键取值。上下文：{image_context}"


def _settings(tmp_path: Path, ingestion_yaml: str = ""):
    path = tmp_path / "settings.yaml"
    path.write_text(_VALID_YAML + ingestion_yaml, encoding="utf-8")
    return load_settings(path)


def _chunk(text: str, index: int = 0) -> Chunk:
    return Chunk(
        id=f"doc_{index:04d}_ab12cd34",
        text=text,
        metadata={"source_path": "a.pdf", "chunk_index": index},
        start_offset=index * 100,
        end_offset=index * 100 + len(text),
        source_ref="doc" + "0" * 61,
    )


def _rows(body: dict[str, Any]) -> list[tuple]:
    return [(r["stage"], r["method"], r["category"], r["calls"]) for r in body["rows"]]


# ---------------------------------------------------------------------------
# ① Chat 一轮（真实 ChatEngine + 真实 DenseRetriever）
# ---------------------------------------------------------------------------


class _UsageChatLLM(BaseLLM):
    """chat()（相关性过滤 / 查询改写）与 chat_stream（生成）都返回 usage。"""

    def __init__(self) -> None:
        self.last_usage = None

    def chat(self, messages, *, trace=None, **kwargs):
        prompt = messages[-1].content
        reply = "[1]" if "Return the numbers" in prompt else "改写后的查询"
        return ChatResponse(
            content=reply, model="mock",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        )

    def chat_stream(self, messages, *, trace=None, **kwargs):
        self.last_usage = None
        yield "答案"
        yield " [1]"
        self.last_usage = {"prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222}


class _UsageEmbedding(BaseEmbedding):
    """覆盖 ``embed_with_usage`` 返回带 usage 的结果（真实 provider 契约形态）。"""

    def __init__(self, usage: dict[str, int] | None = None):
        self._usage = usage
        self._vectors = [[0.1, 0.2, 0.3]]

    @property
    def dimension(self) -> int | None:
        return 3

    def embed(self, texts, *, trace=None, **kwargs):
        return [list(v) for v in self._vectors]

    def embed_with_usage(self, texts, *, trace=None, **kwargs):
        # 与真实 provider 一致：每个输入文本一个向量。
        return EmbeddingResult(
            vectors=[list(self._vectors[0]) for _ in texts], usage=self._usage,
        )


class _FakeStore(BaseVectorStore):
    """返回可控命中的 fake 向量库（真实 DenseRetriever 消费）。"""

    def __init__(self, hits: list[QueryResult]):
        self._hits = hits

    def upsert(self, records: Sequence[Any], *, trace=None) -> int:  # pragma: no cover - 不被触达
        return len(records)

    def get_by_ids(self, ids: Sequence[str]) -> list[QueryResult]:  # pragma: no cover - 不被触达
        return []

    def query(self, vector, top_k=10, *, filters=None, trace=None):
        return list(self._hits)[:top_k]


class _DenseChatRetriever:
    """ChatRetriever duck-type：内部走真实 DenseRetriever（真实 dense_retrieval 打点）。"""

    def __init__(self, dense: DenseRetriever):
        self._dense = dense

    def retrieve(self, query, *, collection=None, top_k=None, trace=None, on_log=None):
        hits = self._dense.retrieve(
            query, top_k or 4,
            filters={"collection": collection} if collection else None, trace=trace,
        )
        # DenseRetriever 返回的已是 RetrievalResult（QueryResult → RetrievalResult 映射在
        # 生产代码内完成），直接透传给 ChatRetrievalResult。
        return ChatRetrievalResult(results=list(hits))


class _FakeRouter:
    """auto 路由 fake：返回预设决策与归一 usage（与 BaseModeRouter 契约同形态）。"""

    backend_name = "fake"
    model = "fake-model"

    def __init__(self, decision: RoutingDecision, *, usage=None, input_tokens=None):
        self._decision = decision
        self.last_usage = usage
        self.last_input_tokens = input_tokens

    def decide(self, query: str, candidates: tuple[str, ...]) -> RoutingDecision:
        return self._decision


def _run_two_auto_turns(tmp_path: Path) -> tuple[TraceContext, TraceContext]:
    """两轮 auto Chat：次轮有历史（过滤 + 改写各一次调用）。返回两条落盘 trace。"""
    store = SessionStore(tmp_path / "chat.db")
    try:
        dense = DenseRetriever(
            _settings(tmp_path),
            embedding_client=_UsageEmbedding(usage={"prompt_tokens": 12, "total_tokens": 12}),
            vector_store=_FakeStore([QueryResult(id="c1", score=0.9, text="片段一", metadata={})]),
        )
        router = _FakeRouter(
            RoutingDecision(mode="hybrid", confidence=0.9, probabilities={"hybrid": 0.9}),
            usage={"prompt_tokens": 200, "completion_tokens": 30, "total_tokens": 230},
            input_tokens=200,
        )
        persisted: list[TraceContext] = []
        engine = ChatEngine(
            retrievers={"hybrid": _DenseChatRetriever(dense)},
            llm=_UsageChatLLM(),
            session_store=store,
            settings=ChatSettings(),
            persist_trace=persisted.append,
            sleep=lambda _s: None,
            mode_router=router,
            auto_candidates=("hybrid",),
            auto_fallback="hybrid",
        )
        first_session = list(engine.run_turn("什么是 RAG？", retrieval="auto"))[0]["session_id"]
        list(engine.run_turn("那检索呢？", retrieval="auto", session_id=first_session))
        return persisted[0], persisted[1]
    finally:
        store.close()


def _chat_expected_summary() -> dict[str, Any]:
    """① 的期望（``stage_tokens`` 直接形态：行内无值为 None 的键）。"""
    return {
        "rows": [
            {
                "stage": "chat_history", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
            },
            {
                "stage": "chat_rewrite", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
            },
            {
                "stage": "mode_routing", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 200, "completion_tokens": 30, "total_tokens": 230,
            },
            {
                "stage": "dense_retrieval", "method": "dense_retriever", "category": "embedding",
                "calls": 1, "prompt_tokens": 12, "total_tokens": 12,
            },
            {
                "stage": "chat_generation", "method": "llm_stream", "category": "llm", "calls": 1,
                "prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222,
            },
        ],
        "totals": {
            "llm": {"calls": 4, "prompt_tokens": 430, "completion_tokens": 52, "total_tokens": 482},
            "embedding": {"calls": 1, "prompt_tokens": 12, "total_tokens": 12},
        },
    }


def test_chat_turn_end_to_end_summary(tmp_path):
    """①：真实 ChatEngine 一轮 → stage_tokens → 行、类别与合计。"""
    _, second = _run_two_auto_turns(tmp_path)
    record = second.to_dict()
    body = TraceService().stage_tokens(record)

    expected = _chat_expected_summary()
    assert body is not None
    # 行与类别（含 method）逐项对上；chat_generation 只出现一次（E4：无 llm_stream 行）。
    assert body["rows"] == expected["rows"]
    assert body["totals"] == expected["totals"]
    assert _rows(body) == [
        ("chat_history", None, "llm", 1),
        ("chat_rewrite", None, "llm", 1),
        ("mode_routing", None, "llm", 1),
        ("dense_retrieval", "dense_retriever", "embedding", 1),
        ("chat_generation", "llm_stream", "llm", 1),
    ]
    # 生产者真实形态抽查：kwargs 顶层 usage / token_usage 与 details 子字典并存于同一条 trace。
    generation = next(s for s in record["stages"] if s["stage"] == "chat_generation")
    assert "details" not in generation and generation["usage"]["total_tokens"] == 222
    dense = next(s for s in record["stages"] if s["stage"] == "dense_retrieval")
    assert dense["details"]["token_usage"]["calls"] == 1


# ---------------------------------------------------------------------------
# ② 摄取一段（真实 transform / encoder）
# ---------------------------------------------------------------------------


class _RefineLLM(BaseLLM):
    """chunk_refiner 的 fake：返回固定文本 + usage。"""

    def __init__(self, usage: dict[str, int]):
        self._usage = usage

    def chat(self, messages, *, trace=None, **kwargs):
        return ChatResponse(content="LLM 重写文本", model="mock", usage=self._usage)


class _EnrichLLM(BaseLLM):
    """metadata_enricher 的 fake：返回合法 JSON + usage。"""

    def __init__(self, usage: dict[str, int]):
        self._usage = usage

    def chat(self, messages, *, trace=None, **kwargs):
        content = '{"title": "T", "summary": "S", "tags": ["a"]}'
        return ChatResponse(content=content, model="mock", usage=self._usage)


class _UsageVisionLLM(BaseVisionLLM):
    """按调用特征路由的 fake Vision：带 ``max_tokens`` = 判型，其余 = 描述。"""

    def __init__(self, *, caption_usage: dict[str, int], classify_usage: dict[str, int]):
        self._caption_usage = caption_usage
        self._classify_usage = classify_usage

    def chat(self, messages, *, trace=None, **kwargs):
        raise AssertionError("ImageCaptioner should call chat_with_image")

    def chat_with_image(self, text, image, *, trace=None, **kwargs):
        if kwargs.get("max_tokens") is not None:
            return ChatResponse(content="table", model="mock-vision", usage=self._classify_usage)
        return ChatResponse(content="图片描述。", model="mock-vision", usage=self._caption_usage)


def _image_chunk(tmp_path: Path, index: int = 0) -> Chunk:
    path = tmp_path / f"img_{index}.png"
    path.write_bytes(b"\x89PNG\r\n\x1a\npng")
    metadata = {
        "source_path": "docs/sample.md",
        "doc_type": "markdown",
        "chunk_index": index,
        "images": [{"id": f"img_{index}", "path": str(path)}],
        "image_refs": [f"img_{index}"],
    }
    return Chunk(
        id=f"doc_{index:04d}_ef34ab12",
        text=f"chunk {index}。\n\n[IMAGE: img_{index}]",
        metadata=metadata,
        start_offset=index * 10,
        end_offset=index * 10 + 100,
        source_ref="doc" + "0" * 61,
    )


def test_ingestion_end_to_end_summary(tmp_path):
    """②：摄取 transform + embedding → stage_tokens → 各 method 行正确且判型不重复计。"""
    trace = TraceContext(trace_type="ingestion")
    refine_usage = {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150}
    enrich_usage = {"prompt_tokens": 200, "completion_tokens": 50, "total_tokens": 250}
    ChunkRefiner(
        _settings(tmp_path, "\ningestion:\n  chunk_refiner:\n    use_llm: true\n"),
        llm=_RefineLLM(refine_usage),
    ).transform([_chunk("原始  噪声  文本", 0), _chunk("第二  段  文本", 1)], trace=trace)
    MetadataEnricher(
        _settings(tmp_path, "\ningestion:\n  metadata_enricher:\n    use_llm: true\n"),
        llm=_EnrichLLM(enrich_usage),
    ).transform([_chunk("# 标题\n正文。", 0)], trace=trace)
    ImageCaptioner(
        _settings(
            tmp_path,
            "\ningestion:\n  image_captioner:\n    enabled: true\n"
            "    type_aware_prompts:\n      enabled: true\n",
        ),
        vision_llm=_UsageVisionLLM(
            caption_usage={"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            classify_usage={"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
        ),
        type_prompts={"table": _TABLE_TEMPLATE},
        classify_prompt="判型。",
    ).transform([_image_chunk(tmp_path)], trace=trace)
    DenseEncoder(
        _settings(tmp_path),
        embedding=_UsageEmbedding(usage={"prompt_tokens": 900, "total_tokens": 900}),
    ).encode([_chunk("甲", 0), _chunk("乙", 1)], trace=trace)

    body = TraceService().stage_tokens(trace.to_dict())

    assert body is not None
    assert body["rows"] == [
        {
            "stage": "transform", "method": "chunk_refiner", "category": "llm", "calls": 2,
            "prompt_tokens": 240, "completion_tokens": 60, "total_tokens": 300,
        },
        {
            "stage": "transform", "method": "metadata_enricher", "category": "llm", "calls": 1,
            "prompt_tokens": 200, "completion_tokens": 50, "total_tokens": 250,
        },
        {
            "stage": "transform", "method": "image_captioner", "category": "llm", "calls": 2,
            "prompt_tokens": 110, "completion_tokens": 51, "total_tokens": 161,
        },
        {
            "stage": "embedding", "method": "dense_encoder", "category": "embedding", "calls": 1,
            "prompt_tokens": 900, "total_tokens": 900,
        },
    ]
    assert body["totals"] == {
        "llm": {"calls": 5, "prompt_tokens": 550, "completion_tokens": 161, "total_tokens": 711},
        "embedding": {"calls": 1, "prompt_tokens": 900, "total_tokens": 900},
    }
    # 判型分量只出现在 details 的 classify_token_usage，未叠加进汇总行（161 == 判型 11 + 描述 150）。
    caption_stage = next(s for s in trace.stages if s["method"] == "image_captioner")
    assert caption_stage["details"]["classify_token_usage"]["total_tokens"] == 11


# ---------------------------------------------------------------------------
# ③ 历史形态（真实 chat_generation 顶层 usage + 生产者真实写法的 sidecar 字段）
# ---------------------------------------------------------------------------


def test_historical_shapes_end_to_end(tmp_path):
    """③：只含 chat_generation 顶层 usage 与 agentic_search 汇总字段的 trace 可出汇总。"""
    first, _ = _run_two_auto_turns(tmp_path)
    real = first.to_dict()
    generation_stages = [s for s in real["stages"] if s["stage"] == "chat_generation"]
    assert generation_stages and "details" not in generation_stages[0]
    # agentic_search 按 mcp_server/tools/agentic_search.py 的真实 details 写法构造。
    agentic_stage = {
        "stage": "agentic_search",
        "elapsed_ms": 500.0,
        "method": "fast",
        "details": {
            "backend": "fast",
            "mode": "fast",
            "evidences": 3,
            "evidence_files": 2,
            "llm_call_count": 2,
            "total_llm_tokens": 1024,
            "elapsed_ms": 480.0,
            "agentic_telemetry": {},
        },
    }
    historical = {**real, "trace_id": "t-historical", "stages": [*generation_stages, agentic_stage]}

    body = TraceService().stage_tokens(historical)

    assert body is not None
    assert _rows(body) == [
        ("chat_generation", "llm_stream", "llm", 1),
        ("agentic_search", "fast", "sidecar_llm", 2),
    ]
    assert body["totals"] == {
        "llm": {"calls": 1, "prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222},
        "sidecar_llm": {"calls": 2, "total_tokens": 1024},
    }


# ---------------------------------------------------------------------------
# ④ 经 API（GET /traces/{id} 的 token_summary 与 ① 一致）
# ---------------------------------------------------------------------------


def _api_client(path: Path) -> TestClient:
    container = ServiceContainer(None, trace_service=TraceService(path))
    return TestClient(create_app(api_settings=ApiSettings(), services=container), raise_server_exceptions=False)


def test_api_detail_token_summary_matches_direct_summary(tmp_path):
    """④：① 的 trace 落盘 → GET /traces/{id} → token_summary 与 ① 完全一致。"""
    _, second = _run_two_auto_turns(tmp_path)
    record = second.to_dict()
    path = tmp_path / "traces.jsonl"
    path.write_text(json.dumps(record) + "\n", encoding="utf-8")

    body = _api_client(path).get(f"/api/v1/traces/{record['trace_id']}").json()

    expected = _chat_expected_summary()
    # API 序列化把行内缺失的 token 分量补为 null（method 保持 null）；
    # TUF2 扩展口径键为可选字段，无扩展键 trace 序列化为 None。
    api_rows = []
    for row in expected["rows"]:
        full = dict(row)
        for key in (
            "prompt_tokens", "completion_tokens", "total_tokens",
            "cached_prompt_tokens", "reasoning_tokens",
        ):
            full.setdefault(key, None)
        api_rows.append(full)
    assert body["token_summary"] == {"rows": api_rows, "totals": expected["totals"]}
