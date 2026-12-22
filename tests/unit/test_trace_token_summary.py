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


class TestTopLevelStageShape:
    """TUS-INT 缺陷 1：``record_stage(name, **data)`` 的 kwargs 在阶段记录顶层。

    Chat 引擎的 mode_routing / chat_history / chat_rewrite / chat_generation 与
    LLM 层的 llm_stream 都写顶层（按各生产者真实写法构造）；检索 / 摄取 / 评估
    各阶段写 details 子字典。汇总对「details 优先、顶层兜底」两侧形态都出数。
    """

    @staticmethod
    def _kw_stage(name, **data):
        return {"stage": name, "elapsed_ms": 1.0, **data}

    def test_chat_generation_top_level_usage(self):
        # 真实写法：engine.py 的 generation dict 经 ** 展开，usage 在顶层。
        stages = [
            self._kw_stage(
                "chat_generation",
                method="hybrid",
                grounded=True,
                chunks=2,
                chars=12,
                fallback=False,
                cancelled=False,
                usage={"prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222},
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "chat_generation", "method": "hybrid", "category": "llm", "calls": 1,
                "prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222,
            },
        ]

    def test_chat_generation_details_without_usage_falls_back_to_top_level(self):
        # 历史 trace：details 只有业务键，usage 在顶层（details 缺键 → 顶层兜底）。
        stages = [
            {"stage": "chat_generation", "elapsed_ms": 1.0, "details": {"chars": 12},
             "usage": {"prompt_tokens": 30, "total_tokens": 30}},
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "chat_generation", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 30, "total_tokens": 30,
            },
        ]

    def test_llm_stream_top_level_usage(self):
        # 真实写法：openai_llm / ollama_llm 的 record_stage("llm_stream", provider=..., usage=...)。
        stages = [
            self._kw_stage(
                "llm_stream",
                provider="openai",
                model="gpt-test",
                usage={"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "llm_stream", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7,
            },
        ]

    def test_e4_dedup_with_top_level_shapes(self):
        # E4 预扫描同口径：顶层 usage 的 chat_generation 也挡掉顶层 usage 的 llm_stream。
        stages = [
            self._kw_stage(
                "llm_stream", provider="openai", model="m",
                usage={"prompt_tokens": 500, "completion_tokens": 100, "total_tokens": 600},
            ),
            self._kw_stage(
                "chat_generation", method="hybrid", chars=12, fallback=False, cancelled=False,
                usage={"prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222},
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert [row["stage"] for row in body["rows"]] == ["chat_generation"]

    def test_mode_routing_top_level_shapes(self):
        # 真实写法（修复后）：UsageAccumulator 形态（calls=1）在顶层，input_tokens 并存。
        fixed = self._kw_stage(
            "mode_routing",
            requested="auto", decided="hybrid", candidates=["hybrid"], backend="system-one",
            confidence=0.9, probabilities=None, fallback_reason=None,
            input_tokens=200,
            token_usage={
                "calls": 1, "calls_with_usage": 1,
                "prompt_tokens": 200, "completion_tokens": 30, "total_tokens": 230,
            },
        )
        # TUS2 中间形态（已落盘兼容）：归一 usage 字典，无 calls 键 → 按 calls=1 兜底。
        legacy_tus2 = self._kw_stage(
            "mode_routing",
            requested="auto", decided="hybrid", candidates=["hybrid"], backend="system-one",
            confidence=0.9, probabilities=None, fallback_reason=None,
            input_tokens=100,
            token_usage={"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105},
        )
        body = _tokens_of(TraceService(), [fixed, legacy_tus2])
        assert body["rows"] == [
            {
                "stage": "mode_routing", "method": None, "category": "llm", "calls": 2,
                "prompt_tokens": 300, "completion_tokens": 35, "total_tokens": 335,
            },
        ]

    def test_mode_routing_top_level_input_tokens_historical(self):
        # 历史 trace：只有顶层 input_tokens（system-one 输入侧）。
        stages = [
            self._kw_stage(
                "mode_routing",
                requested="auto", decided="hybrid", candidates=["hybrid"], backend="system-one",
                confidence=None, probabilities=None, fallback_reason=None, input_tokens=120,
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "mode_routing", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 120,
            },
        ]

    def test_chat_history_and_rewrite_top_level_token_usage(self):
        # 真实写法：engine.py 的 history_info / rewrite_info 经 ** 展开，token_usage 在顶层。
        stages = [
            self._kw_stage(
                "chat_history",
                messages_before=4, messages_after_trim=4, filter_enabled=True,
                filter_called=True, filter_failed=False, turns_dropped=0, messages_after_filter=2,
                token_usage=_token_usage(1, prompt=10, completion=5, total=15),
            ),
            self._kw_stage(
                "chat_rewrite",
                enabled=True, called=True, rewritten=True, failed=False, rewritten_query="改写",
                token_usage=_token_usage(1, prompt=210, completion=12, total=222),
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "chat_history", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
            },
            {
                "stage": "chat_rewrite", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222,
            },
        ]

    def test_sidecar_stages_keep_details_shape(self):
        # 真实写法锁定：agentic_search / tree_search 的 sidecar 字段在 details 子字典。
        stages = [
            {
                "stage": "agentic_search", "elapsed_ms": 1.0, "method": "fast",
                "details": {
                    "backend": "fast", "mode": "fast", "evidences": 3, "evidence_files": 2,
                    "llm_call_count": 3, "total_llm_tokens": 1536, "elapsed_ms": 100.0,
                },
            },
            {
                "stage": "tree_search", "elapsed_ms": 1.0, "method": "pageindex",
                "details": {
                    "backend": "pageindex", "collection": "default", "scoped_paths": 1,
                    "evidences": 2, "filtered_out": 0, "unindexed": None,
                    "llm_call_count": 2, "total_llm_tokens": 2048, "elapsed_ms": 90.0,
                },
            },
        ]
        body = _tokens_of(TraceService(), stages)
        assert [(row["stage"], row["calls"], row["total_tokens"]) for row in body["rows"]] == [
            ("agentic_search", 3, 1536),
            ("tree_search", 2, 2048),
        ]


class TestEvaluationNestedShape:
    """TUS-INT 缺陷 1（核实生产者）：TUS4 的 evaluation 阶段为嵌套形态。

    ``ragas_evaluator`` 写 ``details["token_usage"] = {"generation": ..., "judge":
    ...}``，各子字典为 UsageAccumulator 形态（generation 分量可能为归一 usage
    字典）。汇总并入同一行，calls 与 token 键分别求和。
    """

    def test_generation_and_judge_summed_into_one_row(self):
        stages = [
            _stage(
                "evaluation",
                "ragas_evaluator",
                metrics=["faithfulness"],
                contexts=2,
                has_llm=True,
                has_reference=True,
                token_usage={
                    "generation": {"prompt_tokens": 210, "completion_tokens": 12, "total_tokens": 222},
                    "judge": _token_usage(3, prompt=40, completion=8, total=48),
                },
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "evaluation", "method": "ragas_evaluator", "category": "llm", "calls": 4,
                "prompt_tokens": 250, "completion_tokens": 20, "total_tokens": 270,
            },
        ]

    def test_generation_only_and_judge_only(self):
        stages = [
            _stage(
                "evaluation", "ragas_evaluator",
                token_usage={"generation": {"prompt_tokens": 10, "total_tokens": 10}},
            ),
            _stage(
                "evaluation", "ragas_evaluator",
                token_usage={"judge": _token_usage(2, prompt=5, total=5)},
            ),
            _stage("evaluation", "ragas_evaluator", token_usage={}),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "evaluation", "method": "ragas_evaluator", "category": "llm", "calls": 3,
                "prompt_tokens": 15, "total_tokens": 15,
            },
        ]

    def test_classify_token_usage_not_double_counted(self):
        # image_captioner：token_usage 已含判型调用（usage_acc 全量累加），
        # classify_token_usage 是分量明细，不得再并入同一行重复计数。
        stages = [
            _stage(
                "transform", "image_captioner",
                chunks_in=1, chunks_out=1, images_captioned=1, images_degraded=0,
                images_deduped=0, images_skipped_ocr=0, enabled=True,
                token_usage=_token_usage(2, prompt=110, completion=51, total=161),
                classify_token_usage=_token_usage(1, prompt=10, completion=1, total=11),
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "transform", "method": "image_captioner", "category": "llm", "calls": 2,
                "prompt_tokens": 110, "completion_tokens": 51, "total_tokens": 161,
            },
        ]


class TestHybridAgenticUsage:
    """TUF1：``hybrid`` 阶段 ``agentic_usage`` 子字典 → ``sidecar_llm`` 行。

    对应 TOKEN_USAGE_FOLLOWUPS_SPEC §3.2 汇总规则（D1）：details 存在
    ``agentic_usage`` 时按 sidecar 原生键（``llm_call_count`` /
    ``total_llm_tokens``）出一行，method 沿用阶段 method；无该键时与基线一致
    不产生行。
    """

    def test_hybrid_agentic_usage_maps_to_sidecar_llm(self):
        stages = [
            _stage(
                "hybrid", "hybrid_search",
                routes={"dense": 2, "sparse": 2, "agentic": 2},
                agentic_usage={"llm_call_count": 2, "total_llm_tokens": 1536},
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "hybrid", "method": "hybrid_search", "category": "sidecar_llm", "calls": 2,
                "total_tokens": 1536,
            },
        ]
        assert body["totals"] == {"sidecar_llm": {"calls": 2, "total_tokens": 1536}}

    def test_hybrid_without_agentic_usage_has_no_row(self):
        # 未触发第三路 / 降级时 details 无 agentic_usage 键：不出行（基线一致）。
        stages = [
            _stage("hybrid", "hybrid_search", routes={"dense": 2, "sparse": 2}, degraded=[], fused=4),
        ]
        assert _tokens_of(TraceService(), stages) is None

    def test_hybrid_agentic_usage_without_call_count_has_no_row(self):
        # 缺 llm_call_count 时不出行（与既有 sidecar 阶段「calls 为准」口径一致）。
        stages = [
            _stage("hybrid", "hybrid_search", agentic_usage={"total_llm_tokens": 100}),
        ]
        assert _tokens_of(TraceService(), stages) is None

    def test_hybrid_agentic_usage_calls_only_omits_total(self):
        stages = [
            _stage("hybrid", "hybrid_search", agentic_usage={"llm_call_count": 1}),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {"stage": "hybrid", "method": "hybrid_search", "category": "sidecar_llm", "calls": 1},
        ]
        assert body["totals"] == {"sidecar_llm": {"calls": 1}}

    def test_hybrid_agentic_usage_merges_with_sidecar_stages_by_first_occurrence(self):
        stages = [
            _stage("hybrid", "hybrid_search", agentic_usage={"llm_call_count": 2, "total_llm_tokens": 100}),
            _stage("agentic_search", "fast", llm_call_count=3, total_llm_tokens=200),
        ]
        body = _tokens_of(TraceService(), stages)
        assert [row["stage"] for row in body["rows"]] == ["hybrid", "agentic_search"]
        assert body["totals"] == {"sidecar_llm": {"calls": 5, "total_tokens": 300}}

    def test_hybrid_agentic_usage_invalid_values_ignored(self):
        # 非 int（含 bool）值丢弃：无有效 calls 时不出行。
        stages = [
            _stage("hybrid", "hybrid_search", agentic_usage={"llm_call_count": "3", "total_llm_tokens": True}),
        ]
        assert _tokens_of(TraceService(), stages) is None


class TestExtensionTokenKeys:
    """TUF2：扩展口径键（cached_prompt_tokens / reasoning_tokens）进行与小计。

    扩展键是 prompt / completion 的子集、不计入 ``total_tokens``；没有扩展键
    时行与小计的键集与基线逐字节一致。
    """

    def test_extension_keys_accumulate_into_rows_and_totals(self):
        stages = [
            _stage(
                "chat_generation",
                usage={
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "total_tokens": 150,
                    "prompt_tokens_details": {"cached_tokens": 80},
                    "completion_tokens_details": {"reasoning_tokens": 20},
                },
            ),
            _stage(
                "rerank",
                token_usage={
                    **_token_usage(1, prompt=10, completion=5, total=15),
                    "cached_prompt_tokens": 6,
                },
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "chat_generation", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150,
                "cached_prompt_tokens": 80, "reasoning_tokens": 20,
            },
            {
                "stage": "rerank", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                "cached_prompt_tokens": 6,
            },
        ]
        # 小计逐键累加；total 只含三项之和，不混入扩展键。
        assert body["totals"] == {
            "llm": {
                "calls": 2, "prompt_tokens": 110, "completion_tokens": 55, "total_tokens": 165,
                "cached_prompt_tokens": 86, "reasoning_tokens": 20,
            },
        }

    def test_rows_without_extension_keys_keep_baseline_shape(self):
        """无扩展键时行键集与基线一致（无 None 占位、无新键）。"""
        stages = [
            _stage("chat_history", token_usage=_token_usage(1, prompt=10, total=10)),
            _stage(
                "chat_generation",
                usage={"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        for row in body["rows"]:
            assert "cached_prompt_tokens" not in row
            assert "reasoning_tokens" not in row
        assert body["rows"] == [
            {
                "stage": "chat_history", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 10, "total_tokens": 10,
            },
            {
                "stage": "chat_generation", "method": None, "category": "llm", "calls": 1,
                "prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6,
            },
        ]

    def test_extension_keys_not_counted_into_total_tokens(self):
        stages = [
            _stage(
                "rerank",
                token_usage={
                    "calls": 1,
                    "calls_with_usage": 1,
                    "prompt_tokens": 100,
                    "completion_tokens": 50,
                    "total_tokens": 150,
                    "cached_prompt_tokens": 90,
                    "reasoning_tokens": 40,
                },
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["totals"]["llm"]["total_tokens"] == 150

    def test_evaluation_nested_extension_keys_summed(self):
        """evaluation 嵌套形态（generation / judge）的扩展键分量分别求和。"""
        stages = [
            _stage(
                "evaluation",
                token_usage={
                    "generation": {
                        "calls": 1, "calls_with_usage": 1,
                        "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
                        "reasoning_tokens": 3,
                    },
                    "judge": {
                        "calls": 2, "calls_with_usage": 2,
                        "prompt_tokens": 20, "completion_tokens": 4, "total_tokens": 24,
                        "cached_prompt_tokens": 8,
                    },
                },
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "evaluation", "method": None, "category": "llm", "calls": 3,
                "prompt_tokens": 30, "completion_tokens": 9, "total_tokens": 39,
                "cached_prompt_tokens": 8, "reasoning_tokens": 3,
            },
        ]

    def test_sidecar_rows_never_carry_extension_keys(self):
        """sidecar 类只读 llm_call_count / total_llm_tokens：扩展键不产生列。"""
        stages = [
            _stage(
                "agentic_search",
                "fast",
                llm_call_count=1,
                total_llm_tokens=10,
                cached_prompt_tokens=5,
                reasoning_tokens=2,
            ),
        ]
        body = _tokens_of(TraceService(), stages)
        assert body["rows"] == [
            {
                "stage": "agentic_search", "method": "fast", "category": "sidecar_llm",
                "calls": 1, "total_tokens": 10,
            },
        ]


# ALU3：逐调用明细（llm_usages）不进汇总——开关两态下 stage_tokens() 输出相同
# （AGENTIC_LLM_USAGES_DETAIL_SPEC D5；stage_tokens() 对明细零读取）
class TestLlmUsagesDetailDoesNotAffectSummary:
    def test_agentic_llm_usages_detail_does_not_change_stage_tokens(self):
        usages = [
            {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120, "cached_prompt_tokens": 64},
            {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60, "reasoning_tokens": 7},
        ]
        with_detail = [_stage("agentic_search", "fast", llm_call_count=2, total_llm_tokens=180, llm_usages=usages)]
        without_detail = [_stage("agentic_search", "fast", llm_call_count=2, total_llm_tokens=180)]
        service = TraceService()
        assert service.stage_tokens(_trace(with_detail)) == service.stage_tokens(_trace(without_detail))

    def test_hybrid_agentic_usage_llm_usages_does_not_change_stage_tokens(self):
        usages = [{"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}]
        with_detail = [
            _stage(
                "hybrid",
                "hybrid_search",
                agentic_usage={"llm_call_count": 1, "total_llm_tokens": 12, "llm_usages": usages},
            ),
        ]
        without_detail = [
            _stage("hybrid", "hybrid_search", agentic_usage={"llm_call_count": 1, "total_llm_tokens": 12}),
        ]
        service = TraceService()
        assert service.stage_tokens(_trace(with_detail)) == service.stage_tokens(_trace(without_detail))
