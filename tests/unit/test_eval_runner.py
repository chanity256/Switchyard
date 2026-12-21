"""EvalRunner 单元测试（阶段 H3）。fake HybridSearch + 真 CustomEvaluator，离线。

EV3（EVALUATION_RAGAS_SPEC）：答案生成链路（answer_generator 注入、
contexts/answer 透传、空检索短路、评估失败保留 retrieved_ids、
expected_answer 解析、QueryEvalResult.answer 序列化向后兼容）。
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from core.chat.answer_generator import NOT_FOUND_MESSAGE
from core.query_engine.hybrid_search import HybridSearchError
from core.types import RetrievalResult
from libs.evaluator.custom_evaluator import CustomEvaluator
from observability.evaluation.composite_evaluator import CompositeEvaluator
from observability.evaluation.eval_runner import (
    EvalReport,
    EvalRunner,
    GoldenTestCase,
    QueryEvalResult,
    load_golden_test_set,
)


class FakeHybridSearch:
    """按 query 脚本化返回结果的 fake 检索栈。"""

    def __init__(self, responses: dict[str, list[str]], error_queries: set[str] | None = None):
        self.responses = responses
        self.error_queries = error_queries or set()
        self.calls: list[dict[str, Any]] = []

    def search(self, query, top_k=None, filters=None, trace=None):
        self.calls.append({"query": query, "top_k": top_k, "filters": filters})
        if query in self.error_queries:
            raise HybridSearchError("both routes failed")
        ids = self.responses.get(query, [])
        return [
            RetrievalResult(chunk_id=cid, score=1.0 / (i + 1), text=f"text {cid}", metadata={})
            for i, cid in enumerate(ids)
        ]


def _write_test_set(tmp_path, cases) -> str:
    path = tmp_path / "golden.json"
    path.write_text(json.dumps({"test_cases": cases}), encoding="utf-8")
    return str(path)


class TestLoadGoldenTestSet:
    def test_parses_spec_format(self, tmp_path):
        path = _write_test_set(
            tmp_path,
            [
                {
                    "query": "如何配置 Azure OpenAI？",
                    "expected_chunk_ids": ["c1", "c2"],
                    "expected_sources": ["config_guide.pdf"],
                }
            ],
        )
        cases = load_golden_test_set(path)
        assert cases == [
            GoldenTestCase("如何配置 Azure OpenAI？", ["c1", "c2"], ["config_guide.pdf"])
        ]

    def test_expected_sources_optional(self, tmp_path):
        path = _write_test_set(tmp_path, [{"query": "q", "expected_chunk_ids": ["c1"]}])
        assert load_golden_test_set(path)[0].expected_sources == []

    @pytest.mark.parametrize(
        "payload",
        [
            "{}",
            '{"test_cases": []}',
            '{"test_cases": [{"expected_chunk_ids": ["c"]}], "x": 1}',
            '{"test_cases": [{"query": "q"}]}',
            '{"test_cases": [{"query": "q", "expected_chunk_ids": "c1"}]}',
            '{"test_cases": [{"query": "q", "expected_chunk_ids": ["c"], "expected_sources": "f.pdf"}]}',
        ],
    )
    def test_invalid_payloads_value_error(self, tmp_path, payload):
        path = tmp_path / "golden.json"
        path.write_text(payload, encoding="utf-8")
        with pytest.raises(ValueError):
            load_golden_test_set(path)


class TestEvalRunner:
    def _runner(self, fake_search):
        return EvalRunner(settings=object(), hybrid_search=fake_search, evaluator=CustomEvaluator())

    def test_aggregates_mean_metrics(self, tmp_path):
        path = _write_test_set(
            tmp_path,
            [
                {"query": "q1", "expected_chunk_ids": ["a"]},
                {"query": "q2", "expected_chunk_ids": ["z"]},
            ],
        )
        search = FakeHybridSearch({"q1": ["a", "b"], "q2": ["x", "y"]})
        report = self._runner(search).run(path)
        assert report.total == 2
        assert report.evaluated == 2
        assert report.failed == 0
        # q1: hit_rate=1, mrr=1；q2: hit_rate=0, mrr=0 → 均值 0.5
        assert report.metrics["hit_rate"] == 0.5
        assert report.metrics["mrr"] == 0.5
        assert report.metrics["hit_at_k"] == 0.5

    def test_per_query_details(self, tmp_path):
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["b"]}])
        search = FakeHybridSearch({"q1": ["a", "b"]})
        report = self._runner(search).run(path)
        detail = report.per_query[0]
        assert detail.query == "q1"
        assert detail.retrieved_ids == ["a", "b"]
        assert detail.expected_chunk_ids == ["b"]
        assert detail.metrics["mrr"] == 0.5
        assert detail.error is None

    def test_report_to_dict_json_serializable(self, tmp_path):
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        report = self._runner(FakeHybridSearch({"q1": ["a"]})).run(path)
        data = report.to_dict()
        assert data["total"] == 1
        assert json.dumps(data)  # JSON 可序列化
        assert data["per_query"][0]["retrieved_ids"] == ["a"]

    def test_single_query_failure_isolated(self, tmp_path):
        path = _write_test_set(
            tmp_path,
            [
                {"query": "bad", "expected_chunk_ids": ["a"]},
                {"query": "good", "expected_chunk_ids": ["a"]},
            ],
        )
        search = FakeHybridSearch({"good": ["a"]}, error_queries={"bad"})
        report = self._runner(search).run(path)
        assert report.total == 2
        assert report.evaluated == 1
        assert report.failed == 1
        assert "both routes failed" in report.per_query[0].error
        assert report.metrics["hit_rate"] == 1.0  # 仅按成功 case 聚合

    def test_top_k_and_filters_forwarded_to_search(self, tmp_path):
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        search = FakeHybridSearch({"q1": ["a"]})
        self._runner(search).run(path, top_k=3, filters={"collection": "docs"})
        assert search.calls[0]["top_k"] == 3
        assert search.calls[0]["filters"] == {"collection": "docs"}

    def test_default_evaluator_is_custom(self):
        # evaluator 未注入时缺省 CustomEvaluator（无需 ragas/网络）。
        runner = EvalRunner(settings=object(), hybrid_search=FakeHybridSearch({}))
        assert isinstance(runner.evaluator, CustomEvaluator)


# ---------------------------------------------------------------------------
# EV3（EVALUATION_RAGAS_SPEC）：答案生成链路
# ---------------------------------------------------------------------------


class _FakeAnswerGenerator:
    """记录 select/generate 调用的 fake 答案生成器（鸭子类型满足 EvalRunner 所需面）。"""

    def __init__(self, answer: str = "gen answer", fail: bool = False):
        self.answer = answer
        self.fail = fail
        self.select_calls: list[list[RetrievalResult]] = []
        self.generate_calls: list[dict[str, Any]] = []

    def select(self, results):
        self.select_calls.append(list(results))
        return list(results)

    def generate(self, question, results, *, trace=None, **kwargs):
        self.generate_calls.append(
            {"question": question, "results": list(results), "trace": trace, "kwargs": kwargs}
        )
        if self.fail:
            raise RuntimeError("answer generation failed")
        return self.answer


class _CapturingEvaluator(CustomEvaluator):
    """记录 evaluate 收到 kwargs 的假评估器（继承真 custom 指标语义）。"""

    def __init__(self):
        super().__init__()
        self.captured: list[dict[str, Any]] = []

    def evaluate(self, query, retrieved_ids, golden_ids, *, top_k=None, trace=None, **kwargs):
        self.captured.append(
            {
                "query": query,
                "retrieved_ids": list(retrieved_ids),
                "top_k": top_k,
                **kwargs,
            }
        )
        return super().evaluate(query, retrieved_ids, golden_ids, top_k=top_k, trace=trace, **kwargs)


class _FailingEvaluator(CustomEvaluator):
    def evaluate(self, query, retrieved_ids, golden_ids, *, top_k=None, trace=None, **kwargs):
        raise RuntimeError("ragas judge exploded")


class TestAnswerGenerationChain:
    def _runner(self, fake_search, evaluator=None, answer_generator=None):
        return EvalRunner(
            settings=object(),
            hybrid_search=fake_search,
            evaluator=evaluator if evaluator is not None else CustomEvaluator(),
            answer_generator=answer_generator,
        )

    def test_generator_wired_passes_answer_contexts_expected_answer(self, tmp_path):
        path = _write_test_set(
            tmp_path,
            [{"query": "q1", "expected_chunk_ids": ["a"], "expected_answer": "ref answer"}],
        )
        search = FakeHybridSearch({"q1": ["a", "b"]})
        evaluator = _CapturingEvaluator()
        gen = _FakeAnswerGenerator(answer="gen answer")
        report = self._runner(search, evaluator, gen).run(path)

        captured = evaluator.captured[0]
        assert captured["answer"] == "gen answer"
        assert captured["contexts"] == ["text a", "text b"]  # RetrievalResult.text 真原文
        assert captured["expected_answer"] == "ref answer"
        assert gen.generate_calls[0]["question"] == "q1"
        detail = report.per_query[0]
        assert detail.answer == "gen answer"
        assert detail.to_dict()["answer"] == "gen answer"

    def test_no_generator_custom_path_unchanged(self, tmp_path):
        """不装配 answer_generator：不传 answer/contexts，5 键契约不变（零回归）。"""
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        evaluator = _CapturingEvaluator()
        report = self._runner(FakeHybridSearch({"q1": ["a"]}), evaluator).run(path)
        captured = evaluator.captured[0]
        assert "answer" not in captured
        assert "contexts" not in captured
        assert "expected_answer" not in captured
        detail = report.per_query[0]
        assert detail.answer is None
        assert set(detail.to_dict().keys()) == {
            "query",
            "retrieved_ids",
            "expected_chunk_ids",
            "metrics",
            "error",
        }

    def test_empty_retrieval_short_circuits_without_llm(self, tmp_path):
        """空检索：不调 generate，答案为未命中文案，contexts 为空列表。"""
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        evaluator = _CapturingEvaluator()
        gen = _FakeAnswerGenerator()
        report = self._runner(FakeHybridSearch({"q1": []}), evaluator, gen).run(path)
        assert gen.generate_calls == []  # 不调 LLM
        captured = evaluator.captured[0]
        assert captured["answer"] == NOT_FOUND_MESSAGE
        assert captured["contexts"] == []
        assert report.per_query[0].answer == NOT_FOUND_MESSAGE

    def test_evaluation_failure_preserves_retrieved_ids_and_answer(self, tmp_path):
        """评估阶段失败：保留 retrieved_ids 与已生成 answer（EV3 容错修正）。"""
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        gen = _FakeAnswerGenerator(answer="gen answer")
        report = self._runner(
            FakeHybridSearch({"q1": ["a", "b"]}), _FailingEvaluator(), gen
        ).run(path)
        detail = report.per_query[0]
        assert report.failed == 1
        assert detail.retrieved_ids == ["a", "b"]  # 不再被抹空
        assert detail.answer == "gen answer"
        assert "ragas judge exploded" in detail.error

    def test_retrieval_failure_still_empties_retrieved_ids(self, tmp_path):
        """检索本身失败：retrieved_ids 置空（H3 既有语义不变）。"""
        path = _write_test_set(tmp_path, [{"query": "bad", "expected_chunk_ids": ["a"]}])
        gen = _FakeAnswerGenerator()
        report = self._runner(
            FakeHybridSearch({}, error_queries={"bad"}), _CapturingEvaluator(), gen
        ).run(path)
        detail = report.per_query[0]
        assert detail.retrieved_ids == []
        assert detail.answer is None  # 检索失败不进入答案生成
        assert "both routes failed" in detail.error


class TestExpectedAnswerParsing:
    def test_expected_answer_parsed(self, tmp_path):
        path = _write_test_set(
            tmp_path,
            [{"query": "q", "expected_chunk_ids": ["c"], "expected_answer": "ref"}],
        )
        assert load_golden_test_set(path)[0].expected_answer == "ref"

    def test_expected_answer_optional(self, tmp_path):
        path = _write_test_set(tmp_path, [{"query": "q", "expected_chunk_ids": ["c"]}])
        assert load_golden_test_set(path)[0].expected_answer is None

    def test_non_str_expected_answer_value_error(self, tmp_path):
        path = _write_test_set(
            tmp_path, [{"query": "q", "expected_chunk_ids": ["c"], "expected_answer": 42}]
        )
        with pytest.raises(ValueError, match="expected_answer"):
            load_golden_test_set(path)


# ---------------------------------------------------------------------------
# TUS4（TOKEN_USAGE_STATS_SPEC D8）：token_usage 报告字段（只在有值时出键）
# ---------------------------------------------------------------------------


_GEN_USAGE = {"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12}
_JUDGE_USAGE = {"prompt_tokens": 6, "completion_tokens": 2, "total_tokens": 8}


class _GenWithUsage:
    """鸭子类型答案生成器：generate 后置 last_usage（模拟 AnswerGenerator TUS4 行为）。"""

    def __init__(self, answer: str = "gen answer", usage: dict[str, int] | None = _GEN_USAGE):
        self.answer = answer
        self.usage = usage
        self.last_usage: dict[str, int] | None = None

    def select(self, results):
        return list(results)

    def generate(self, question, results, *, trace=None, **kwargs):
        self.last_usage = dict(self.usage) if self.usage else None
        return self.answer


class _RagasLikeEvaluator(CustomEvaluator):
    """CustomEvaluator + last_judge_usage 置位（模拟 RagasEvaluator TUS4 行为）。"""

    def __init__(self, usage: dict[str, int] | None = _JUDGE_USAGE):
        super().__init__()
        self.usage = usage
        self.last_judge_usage: dict[str, int] | None = None

    def evaluate(self, query, retrieved_ids, golden_ids, *, top_k=None, trace=None, **kwargs):
        self.last_judge_usage = dict(self.usage) if self.usage else None
        return super().evaluate(query, retrieved_ids, golden_ids, top_k=top_k, trace=trace, **kwargs)


class _FailingRagasLikeEvaluator(_RagasLikeEvaluator):
    """先置 judge 已计用量再抛错（模拟评估中途失败，TUF4/D4 场景）。"""

    def evaluate(self, query, retrieved_ids, golden_ids, *, top_k=None, trace=None, **kwargs):
        self.last_judge_usage = dict(self.usage) if self.usage else None
        raise RuntimeError("ragas judge exploded")


class _QueryConditionalFailingEvaluator(_RagasLikeEvaluator):
    """仅对指定 query 抛错（其余照常成功），用于成功/失败混合批次。"""

    def __init__(self, fail_query: str, usage: dict[str, int] | None = _JUDGE_USAGE):
        super().__init__(usage=usage)
        self.fail_query = fail_query

    def evaluate(self, query, retrieved_ids, golden_ids, *, top_k=None, trace=None, **kwargs):
        self.last_judge_usage = dict(self.usage) if self.usage else None
        if query == self.fail_query:
            raise RuntimeError("ragas judge exploded")
        return super().evaluate(query, retrieved_ids, golden_ids, top_k=top_k, trace=trace, **kwargs)


class TestTokenUsageReporting:
    def test_query_result_to_dict_without_usage_has_baseline_keys(self):
        result = QueryEvalResult(
            query="q", retrieved_ids=["a"], expected_chunk_ids=["a"], metrics={"hit_rate": 1.0}
        )
        data = result.to_dict()
        assert set(data.keys()) == {"query", "retrieved_ids", "expected_chunk_ids", "metrics", "error"}

    def test_query_result_to_dict_with_token_usage_conditional_key(self):
        result = QueryEvalResult(
            query="q",
            retrieved_ids=["a"],
            expected_chunk_ids=["a"],
            metrics={},
            answer="ans",
            token_usage={"generation": dict(_GEN_USAGE), "judge": dict(_JUDGE_USAGE)},
        )
        data = result.to_dict()
        assert set(data.keys()) == {
            "query",
            "retrieved_ids",
            "expected_chunk_ids",
            "metrics",
            "error",
            "answer",
            "token_usage",
        }
        assert data["token_usage"] == {"generation": _GEN_USAGE, "judge": _JUDGE_USAGE}
        json.dumps(data)  # 报告 JSON 可序列化

    def test_report_to_dict_without_usage_has_baseline_keys(self, tmp_path):
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=CustomEvaluator(),
        ).run(path)
        data = report.to_dict()
        assert set(data.keys()) == {"total", "evaluated", "failed", "metrics", "per_query"}
        assert report.token_usage is None

    def test_runner_collects_generation_and_judge_usage(self, tmp_path):
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        gen = _GenWithUsage()
        evaluator = _RagasLikeEvaluator()
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a", "b"]}),
            evaluator=evaluator,
            answer_generator=gen,
        ).run(path)
        detail = report.per_query[0]
        assert detail.token_usage == {"generation": _GEN_USAGE, "judge": _JUDGE_USAGE}
        assert report.token_usage == {"generation": _GEN_USAGE, "judge": _JUDGE_USAGE}
        json.dumps(report.to_dict())

    def test_runner_aggregates_token_usage_across_cases(self, tmp_path):
        path = _write_test_set(
            tmp_path,
            [
                {"query": "q1", "expected_chunk_ids": ["a"]},
                {"query": "q2", "expected_chunk_ids": ["b"]},
            ],
        )
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"], "q2": ["b"]}),
            evaluator=_RagasLikeEvaluator(),
            answer_generator=_GenWithUsage(),
        ).run(path)
        assert report.token_usage == {
            "generation": {
                "prompt_tokens": 20,
                "completion_tokens": 4,
                "total_tokens": 24,
            },
            "judge": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16},
        }

    def test_runner_without_usage_report_matches_baseline(self, tmp_path):
        """生成器无 last_usage 属性 + 评估器无 last_judge_usage 属性：报告与基线一致。"""
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=CustomEvaluator(),
            answer_generator=_FakeAnswerGenerator(),
        ).run(path)
        assert report.per_query[0].token_usage is None
        assert report.token_usage is None
        assert set(report.to_dict().keys()) == {"total", "evaluated", "failed", "metrics", "per_query"}

    def test_runner_generation_usage_without_judge(self, tmp_path):
        """judge 无钩子（custom）：只出 generation 子键。"""
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=CustomEvaluator(),
            answer_generator=_GenWithUsage(),
        ).run(path)
        assert report.per_query[0].token_usage == {"generation": _GEN_USAGE}
        assert report.token_usage == {"generation": _GEN_USAGE}

    def test_runner_empty_retrieval_does_not_inherit_stale_generation_usage(self, tmp_path):
        """空检索短路不读 last_usage：共享生成器上一题残留不串到本条。"""
        path = _write_test_set(
            tmp_path,
            [
                {"query": "q1", "expected_chunk_ids": ["a"]},
                {"query": "q2", "expected_chunk_ids": ["b"]},
            ],
        )
        gen = _GenWithUsage()
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"], "q2": []}),  # q2 空检索
            evaluator=_RagasLikeEvaluator(),
            answer_generator=gen,
        ).run(path)
        assert report.per_query[1].answer == NOT_FOUND_MESSAGE
        assert report.per_query[1].token_usage == {"judge": _JUDGE_USAGE}  # 无 generation

    def test_runner_evaluation_failure_carries_generation_usage(self, tmp_path):
        """TUF4（D4）：评估阶段失败的条目带已在手的 generation 用量。

        既有断言预期变更（原 test_runner_evaluation_failure_has_no_token_usage
        断言失败条目 token_usage 为 None）：D4 裁决「花掉的就是花掉的」，生成
        成功、评估失败的常见情形不再丢 generation 用量。本例评估器无
        last_judge_usage 属性（custom），故只有 generation 子键。
        """
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=_FailingEvaluator(),
            answer_generator=_GenWithUsage(),
        ).run(path)
        assert report.failed == 1
        detail = report.per_query[0]
        assert detail.error == "ragas judge exploded"
        assert detail.token_usage == {"generation": _GEN_USAGE}
        assert report.token_usage == {"generation": _GEN_USAGE}  # 整批合计计入失败条目
        json.dumps(report.to_dict())

    def test_runner_evaluation_failure_carries_generation_and_judge_usage(self, tmp_path):
        """TUF4（D4）：评估中途失败且 judge 已计部分用量时两桶齐全。"""
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=_FailingRagasLikeEvaluator(),
            answer_generator=_GenWithUsage(),
        ).run(path)
        assert report.failed == 1
        detail = report.per_query[0]
        assert detail.token_usage == {"generation": _GEN_USAGE, "judge": _JUDGE_USAGE}
        assert report.token_usage == {"generation": _GEN_USAGE, "judge": _JUDGE_USAGE}
        json.dumps(report.to_dict())

    def test_runner_evaluation_failure_without_usage_matches_baseline(self, tmp_path):
        """TUF4（D4）边界：失败条目无任何用量时报告 JSON 与基线一致。

        无生成器（generation_usage 为 None）+ 评估器无 last_judge_usage：
        token_usage 不出键，to_dict() 保持 H3 五键 + EV3 条件键契约。
        """
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=_FailingEvaluator(),
        ).run(path)
        assert report.failed == 1
        detail = report.per_query[0]
        assert detail.token_usage is None
        assert report.token_usage is None
        data = detail.to_dict()
        assert set(data.keys()) == {"query", "retrieved_ids", "expected_chunk_ids", "metrics", "error"}

    def test_runner_aggregate_counts_failed_entry_usage(self, tmp_path):
        """TUF4（D4）：整批合计计入失败条目（成功条目照常累加）。

        q1 成功（generation + judge），q2 生成成功但评估中途失败（judge 已计
        部分仍在）——合计为两题 generation 之和 + 两题 judge 之和。
        """
        path = _write_test_set(
            tmp_path,
            [
                {"query": "q1", "expected_chunk_ids": ["a"]},
                {"query": "q2", "expected_chunk_ids": ["b"]},
            ],
        )
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"], "q2": ["b"]}),
            evaluator=_QueryConditionalFailingEvaluator(fail_query="q2"),
            answer_generator=_GenWithUsage(),
        ).run(path)
        assert report.evaluated == 1
        assert report.failed == 1
        assert report.per_query[1].error == "ragas judge exploded"
        assert report.per_query[1].token_usage == {
            "generation": _GEN_USAGE,
            "judge": _JUDGE_USAGE,
        }
        assert report.token_usage == {
            "generation": {"prompt_tokens": 20, "completion_tokens": 4, "total_tokens": 24},
            "judge": {"prompt_tokens": 12, "completion_tokens": 4, "total_tokens": 16},
        }
        json.dumps(report.to_dict())

    def test_runner_forwards_generation_usage_to_evaluator_kwargs(self, tmp_path):
        """generation 用量经 generation_token_usage kwarg 传给评估器（trace details 用）。"""
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        evaluator = _CapturingEvaluator()
        EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=evaluator,
            answer_generator=_GenWithUsage(),
        ).run(path)
        assert evaluator.captured[0]["generation_token_usage"] == _GEN_USAGE

    def test_runner_does_not_forward_generation_usage_when_absent(self, tmp_path):
        """无用量时不新增 kwarg（CustomEvaluator 收到的键与基线一致）。"""
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        evaluator = _CapturingEvaluator()
        EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=evaluator,
            answer_generator=_GenWithUsage(usage=None),
        ).run(path)
        assert "generation_token_usage" not in evaluator.captured[0]

    def test_runner_composite_ragas_judge_usage_reaches_report(self, monkeypatch, tmp_path):
        """composite+ragas 组合：judge 桶不再静默丢失（TUR2，38 号 D8 承诺路径）。

        CompositeEvaluator 聚合成员 RagasEvaluator 的 last_judge_usage，运行器
        经顶层 getattr 统一读取；assembly.py ragas.enabled=true 时正是本组合。
        """
        from observability.evaluation.ragas_adapters import (
            build_ragas_embeddings,
            build_ragas_llm,
        )
        from observability.evaluation.ragas_evaluator import RagasEvaluator
        from tests.unit.test_ragas_adapters import (
            FakePromptValue,
            _UsageEmbedding,
            _UsageLLM,
            _install_ragas_stubs,
        )

        _install_ragas_stubs(monkeypatch)
        llm_adapter = build_ragas_llm(
            _UsageLLM(usage={"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4})
        )
        emb_adapter = build_ragas_embeddings(_UsageEmbedding(usage={"total_tokens": 2}))

        def evaluate_fn(**kwargs):
            llm_adapter.generate_text(FakePromptValue("judge prompt"), n=2)
            emb_adapter.embed_documents(["a", "bb"])
            return {"faithfulness": 0.9}

        ragas = RagasEvaluator(
            llm=llm_adapter,
            embeddings=emb_adapter,
            metrics_fn=lambda: ["faithfulness"],
            evaluate_fn=evaluate_fn,
        )
        composite = CompositeEvaluator([ragas, CustomEvaluator()])
        path = _write_test_set(tmp_path, [{"query": "q1", "expected_chunk_ids": ["a"]}])
        report = EvalRunner(
            settings=object(),
            hybrid_search=FakeHybridSearch({"q1": ["a"]}),
            evaluator=composite,
            answer_generator=_GenWithUsage(),
        ).run(path)
        judge_bucket = {"prompt_tokens": 6, "completion_tokens": 2, "total_tokens": 10}
        assert report.per_query[0].token_usage["judge"] == judge_bucket
        assert report.token_usage["judge"] == judge_bucket
        json.dumps(report.to_dict())  # 报告 JSON 可序列化
