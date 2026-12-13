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
from observability.evaluation.eval_runner import (
    EvalRunner,
    GoldenTestCase,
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
