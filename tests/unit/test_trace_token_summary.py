"""TUS5：``TraceService.stage_tokens`` 来源映射、去重、合并与 totals 口径。

对应 TOKEN_USAGE_STATS_SPEC §3.4（D3 分类、D6 缺失语义、E4 去重）与 §4 TUS5 用例；
全部离线、零网络、零真实模型。
"""

from __future__ import annotations

from observability.dashboard.services.trace_service import TraceService


def _stage(name, method=None, **details):
    return {"stage": name, "elapsed_ms": 1.0, "method": method, "details": details}


def _token_usage(calls, prompt=None, completion=None, total=None):
    usage = {"calls": calls, "calls_with_usage": calls if prompt is not None else 0}
    if prompt is not None:
        usage["prompt_tokens"] = prompt
    if completion is not None:
        usage["completion_tokens"] = completion
    if total is not None:
        usage["total_tokens"] = total
    return usage


def _trace(stages, trace_type="query"):
    return {
        "trace_id": "t",
        "trace_type": trace_type,
        "started_at": "2026-12-21T00:00:00+00:00",
        "metadata": {},
        "stages": stages,
    }


def _tokens_of(service: TraceService, stages):
    return service.stage_tokens(_trace(stages))


class TestSourceMapping:
    """§3.4 来源映射全表：逐阶段断言读取字段与类别。"""

    def test_token_usage_stages_map_to_llm(self):
        stages = [
            _stage("chat_history", token_usage=_token_usage(2, prompt=10, completion=5, total=15)),
            _stage("chat_rewrite", token_usage=_token_usage(1, prompt=210, completion=12, total=222)),
            _stage("rerank", token_usage=_token_usage(1, prompt=80, completion=0, total=80)),
            _stage("evaluation", token_usage=_token_usage(3, prompt=40, completion=8, total=48)),
            _stage("transform", "chunk_refiner", token_usage=_token_usage(2, prompt=7, completion=3, total=10)),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "chat_history", "method": None, "category": "llm", "calls": 2,
                "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
            },
            {
                "stage": "chat_rewrite", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222,
            },
            {
                "stage": "rerank", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 80, "completion_tokens": 0, "total_tokens": 80,
            },
            {
                "stage": "evaluation", "method": None, "category": "llm", "calls": 3,
                "prompt_tokens": 40, "completion_tokens": 8, "total_tokens": 48,
            },
            {
                "stage": "transform", "method": "chunk_refiner", "category": "llm", "calls": 2,
                "prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10,
            },
        ]
        assert body["totals"] == {
            "llm": {"calls": 9, "prompt_tokens": 347, "completion_tokens": 28, "total_tokens": 375},
        }

    def test_embedding_stages_map_to_embedding_without_completion(self):
        stages = [
            _stage("dense_retrieval", token_usage=_token_usage(1, prompt=30, total=30)),
            _stage("embedding", "dense_encoder", token_usage=_token_usage(4, prompt=900, total=900)),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "dense_retrieval", "method": None, "category": "embedding", "calls": 1,
                "prompt_tokens": 30, "total_tokens": 30,
            },
            {
                "stage": "embedding", "method": "dense_encoder", "category": "embedding", "calls": 4,
                "prompt_tokens": 900, "total_tokens": 900,
            },
        ]
        assert body["totals"] == {"embedding": {"calls": 5, "prompt_tokens": 930, "total_tokens": 930}}

    def test_sidecar_stages_map_to_sidecar_llm(self):
        stages = [
            _stage("agentic_search", "fast", llm_call_count=3, total_llm_tokens=1536),
            _stage("tree_search", "pageindex", llm_call_count=2, total_llm_tokens=2048),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "agentic_search", "method": "fast", "category": "sidecar_llm", "calls": 3,
                "total_tokens": 1536,
            },
            {
                "stage": "tree_search", "method": "pageindex", "category": "sidecar_llm", "calls": 2,
                "total_tokens": 2048,
            },
        ]
        assert body["totals"] == {"sidecar_llm": {"calls": 5, "total_tokens": 3584}}

    def test_chat_generation_usage_normalized_and_counted_once(self):
        stages = [
            _stage("chat_generation", usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}),
            _stage("chat_generation", usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "chat_generation", "method": None, "category": "llm", "calls": 2,
                "prompt_tokens": 110, "completion_tokens": 25, "total_tokens": 135,
            },
        ]

    def test_chat_generation_total_derived_when_missing(self):
        # provider usage 缺 total_tokens 时由 normalize_usage 求和（TUS1 语义）。
        stages = [_stage("chat_generation", usage={"prompt_tokens": 100, "completion_tokens": 20})]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"][0]["total_tokens"] == 120

    def test_llm_stream_counted_when_no_chat_generation(self):
        stages = [_stage("llm_stream", usage={"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7})]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "llm_stream", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7,
            },
        ]

    def test_mode_routing_prefers_token_usage(self):
        stages = [
            _stage(
                "mode_routing",
                input_tokens=999,
                token_usage=_token_usage(2, prompt=50, completion=6, total=56),
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "mode_routing", "method": None, "category": "llm", "calls": 2,
                "prompt_tokens": 50, "completion_tokens": 6, "total_tokens": 56,
            },
        ]


class TestLlmStreamDedup:
    """E4：同一 trace 已有带 usage 的 chat_generation 时跳过 llm_stream。"""

    def test_llm_stream_skipped_when_chat_generation_has_usage(self):
        stages = [
            _stage("llm_stream", usage={"prompt_tokens": 500, "completion_tokens": 100, "total_tokens": 600}),
            _stage("chat_generation", usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}),
        ]
        body = _tokens_of(TraceService(), stages)
        assert [row["stage"] for row in body["rows"]] == ["chat_generation"]
        assert body["totals"] == {
            "llm": {"calls": 1, "prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }

    def test_llm_stream_kept_when_chat_generation_has_no_usage(self):
        stages = [
            _stage("llm_stream", usage={"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7}),
            _stage("chat_generation", chars=12),  # 空检索短路：无 usage
        ]
        body = _tokens_of(TraceService(), stages)
        assert [row["stage"] for row in body["rows"]] == ["llm_stream"]


class TestHistoricalShapes:
    """历史 trace 形态：只有 input_tokens / 只有 sidecar 字段 / 只有 chat_generation.usage。"""

    def test_mode_routing_falls_back_to_input_tokens(self):
        stages = [_stage("mode_routing", input_tokens=120)]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "mode_routing", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 120,
            },
        ]
        assert body["totals"] == {"llm": {"calls": 1, "prompt_tokens": 120}}

    def test_only_sidecar_fields(self):
        stages = [_stage("agentic_search", llm_call_count=4, total_llm_tokens=4096)]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "agentic_search", "method": None, "category": "sidecar_llm", "calls": 4,
                "total_tokens": 4096,
            },
        ]
        assert body["totals"] == {"sidecar_llm": {"calls": 4, "total_tokens": 4096}}

    def test_only_chat_generation_usage(self):
        stages = [
            _stage("dense_retrieval", top_k=8, hits=3),
            _stage("chat_generation", usage={"prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222}),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "chat_generation", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222,
            },
        ]
        assert body["totals"] == {
            "llm": {"calls": 1, "prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222},
        }


class TestMergeAndOrdering:
    def test_method_grouping_and_first_occurrence_order(self):
        stages = [
            _stage("transform", "chunk_refiner", token_usage=_token_usage(1, prompt=5, total=5)),
            _stage("transform", "metadata_enricher", token_usage=_token_usage(1, prompt=7, total=7)),
            _stage("transform", "chunk_refiner", token_usage=_token_usage(1, prompt=3, total=3)),
            _stage("transform", "image_captioner", token_usage=_token_usage(1, prompt=9, total=9)),
        ]
        body = _tokens_of(TraceService(), stages)
        assert [(row["stage"], row["method"], row["calls"]) for row in body["rows"]] == [
            ("transform", "chunk_refiner", 2),
            ("transform", "metadata_enricher", 1),
            ("transform", "image_captioner", 1),
        ]
        assert [row["prompt_tokens"] for row in body["rows"]] == [8, 7, 9]

    def test_rows_order_follows_first_occurrence(self):
        stages = [
            _stage("agentic_search", llm_call_count=1, total_llm_tokens=10),
            _stage("chat_generation", usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}),
            _stage("embedding", "dense_encoder", token_usage=_token_usage(1, prompt=4, total=4)),
        ]
        body = _tokens_of(TraceService(), stages)
        assert [(row["category"], row["stage"]) for row in body["rows"]] == [
            ("sidecar_llm", "agentic_search"),
            ("llm", "chat_generation"),
            ("embedding", "embedding"),
        ]
        assert list(body["totals"]) == ["sidecar_llm", "llm", "embedding"]

    def test_totals_accumulate_token_keys_only_when_seen(self):
        stages = [
            _stage("dense_retrieval", token_usage=_token_usage(1, prompt=30, total=30)),
            _stage("chat_generation", usage={"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["totals"] == {
            "embedding": {"calls": 1, "prompt_tokens": 30, "total_tokens": 30},
            "llm": {"calls": 1, "prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
        }

    def test_calls_without_usage_still_visible(self):
        # D6：调用了但 provider 全程未回 usage —— 行保留 calls，token 键缺省。
        stages = [_stage("transform", "chunk_refiner", token_usage={"calls": 3, "calls_with_usage": 0})]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {"stage": "transform", "method": "chunk_refiner", "category": "llm", "calls": 3},
        ]
        assert body["totals"] == {"llm": {"calls": 3}}


class TestNoRows:
    def test_returns_none_without_token_data(self):
        stages = [
            _stage("dense_retrieval", top_k=8, hits=3),
            _stage("chat_generation", chars=12),
            _stage("mode_routing", model="system-one"),
            _stage("sparse_retrieval", hits=5),
        ]
        assert _tokens_of(TraceService(), stages) is None

    def test_returns_none_for_empty_stages(self):
        assert _tokens_of(TraceService(), []) is None

    def test_returns_none_for_unmapped_stages_only(self):
        stages = [
            _stage("storage", "image_storage", action="put", images=3),
            _stage("load", source_path="a.md"),
        ]
        assert _tokens_of(TraceService(), stages) is None

    def test_invalid_values_are_ignored(self):
        stages = [
            _stage("chat_generation", usage={"prompt_tokens": "many", "total_tokens": None}),
            _stage("agentic_search", llm_call_count="3", total_llm_tokens="1024"),
            _stage("rerank", token_usage={"calls": True}),
        ]
        assert _tokens_of(TraceService(), stages) is None
