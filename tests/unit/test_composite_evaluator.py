"""CompositeEvaluator 单元测试（阶段 H2）。"""

from __future__ import annotations

from typing import Any

import pytest

from core.trace.trace_context import TraceContext
from libs.evaluator.base_evaluator import BaseEvaluator
from libs.evaluator.custom_evaluator import CustomEvaluator
from observability.evaluation.composite_evaluator import CompositeEvaluator
from observability.evaluation.ragas_evaluator import RagasEvaluator


class FakeEvaluator(BaseEvaluator):
    """可脚本化 fake：固定 metrics / 抛异常 / 记录调用参数。"""

    def __init__(self, name: str, metrics: dict[str, Any] | None = None, error: Exception | None = None):
        self._name = name
        self._metrics = metrics or {}
        self._error = error
        self.calls: list[dict[str, Any]] = []

    @property
    def name(self) -> str:
        return self._name

    def evaluate(self, query, retrieved_ids, golden_ids, *, top_k=None, trace=None, **kwargs):
        self.calls.append(
            {
                "query": query,
                "retrieved_ids": list(retrieved_ids),
                "golden_ids": list(golden_ids),
                "top_k": top_k,
                "kwargs": dict(kwargs),
            }
        )
        if self._error is not None:
            raise self._error
        return dict(self._metrics)


class TestConstruction:
    def test_empty_evaluators_value_error(self):
        with pytest.raises(ValueError):
            CompositeEvaluator([])

    def test_non_base_evaluator_type_error(self):
        with pytest.raises(TypeError):
            CompositeEvaluator([CustomEvaluator(), object()])  # type: ignore[list-item]

    def test_from_settings_combines_backends(self, monkeypatch, tmp_path):
        # 复用仓库默认 settings（evaluation.backends = [ragas, custom]）→ 工厂组合。
        from pathlib import Path

        from core.settings import load_settings

        repo_config = Path(__file__).resolve().parents[2] / "config" / "settings.yaml"
        monkeypatch.chdir(tmp_path)  # 数据目录落临时区
        settings = load_settings(str(repo_config))
        assert settings.evaluation.backends == ["ragas", "custom"]
        composite = CompositeEvaluator.from_settings(settings)
        names = [e.name for e in composite.evaluators]
        assert names == ["ragas", "custom"]
        assert isinstance(composite.evaluators[0], RagasEvaluator)
        assert isinstance(composite.evaluators[1], CustomEvaluator)


class TestEvaluation:
    def test_merges_metrics_from_multiple_evaluators(self):
        e1 = FakeEvaluator("custom", {"hit_rate": 1.0, "mrr": 0.5})
        e2 = FakeEvaluator(
            "ragas", {"faithfulness": 0.9, "answer_relevancy": 0.8}
        )
        composite = CompositeEvaluator([e1, e2])
        metrics = composite.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics == {
            "hit_rate": 1.0,
            "mrr": 0.5,
            "faithfulness": 0.9,
            "answer_relevancy": 0.8,
        }

    def test_all_evaluators_receive_same_args_and_kwargs(self):
        e1 = FakeEvaluator("e1", {"a": 1.0})
        e2 = FakeEvaluator("e2", {"b": 2.0})
        composite = CompositeEvaluator([e1, e2])
        composite.evaluate("q", ["c1", "c2"], ["c1"], top_k=3, answer="ans")
        for e in (e1, e2):
            assert len(e.calls) == 1
            call = e.calls[0]
            assert call["query"] == "q"
            assert call["retrieved_ids"] == ["c1", "c2"]
            assert call["golden_ids"] == ["c1"]
            assert call["top_k"] == 3
            assert call["kwargs"] == {"answer": "ans"}

    def test_metric_key_collision_prefixed_symmetrically(self):
        e1 = FakeEvaluator("custom", {"score": 1.0, "unique_a": 1.0})
        e2 = FakeEvaluator("ragas", {"score": 0.5, "unique_b": 2.0})
        composite = CompositeEvaluator([e1, e2])
        metrics = composite.evaluate("q", ["c1"], ["c1"])
        assert metrics == {
            "custom.score": 1.0,
            "ragas.score": 0.5,
            "unique_a": 1.0,
            "unique_b": 2.0,
        }

    def test_single_evaluator_runs_without_pool(self):
        e = FakeEvaluator("solo", {"x": 1.0})
        composite = CompositeEvaluator([e])
        assert composite.evaluate("q", ["c1"], ["c1"]) == {"x": 1.0}

    def test_non_numeric_metrics_filtered(self):
        e = FakeEvaluator("e", {"ok": 1, "bad": object()})
        composite = CompositeEvaluator([e])
        assert composite.evaluate("q", ["c1"], ["c1"]) == {"ok": 1.0}

    def test_failing_evaluator_isolated(self):
        bad = FakeEvaluator("bad", error=RuntimeError("boom"))
        good = FakeEvaluator("good", {"hit_rate": 1.0})
        composite = CompositeEvaluator([bad, good])
        metrics = composite.evaluate("q", ["c1"], ["c1"])
        assert metrics == {"hit_rate": 1.0}
        assert composite.last_errors == {"bad": "boom"}

    def test_last_errors_reset_each_call(self):
        bad = FakeEvaluator("bad", error=RuntimeError("boom"))
        good = FakeEvaluator("good", {"x": 1.0})
        composite = CompositeEvaluator([bad, good])
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_errors
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_errors == {"bad": "boom"}  # 仍只含本次失败


class TestTrace:
    def test_records_composite_stage(self):
        e1 = FakeEvaluator("custom", {"hit_rate": 1.0})
        e2 = FakeEvaluator("ragas", {"faithfulness": 0.9})
        composite = CompositeEvaluator([e1, e2])
        trace = TraceContext()
        composite.evaluate("q", ["c1"], ["c1"], answer="a", trace=trace)
        stage = trace.get_stage("evaluation")
        assert stage is not None
        assert stage["method"] == "composite_evaluator"
        assert stage["details"]["evaluators"] == ["custom", "ragas"]
        assert stage["details"]["metrics_by_evaluator"]["custom"] == ["hit_rate"]
        assert stage["details"]["errors"] == {}

    def test_trace_forwarded_to_sub_evaluators(self):
        e = FakeEvaluator("e", {"x": 1.0})
        composite = CompositeEvaluator([e])
        trace = TraceContext()
        composite.evaluate("q", ["c1"], ["c1"], trace=trace)
        assert len(trace.stages) >= 1

    def test_no_trace_no_error(self):
        composite = CompositeEvaluator([FakeEvaluator("e", {"x": 1.0})])
        assert composite.evaluate("q", ["c1"], ["c1"]) == {"x": 1.0}


class TestContract:
    def test_is_base_evaluator(self):
        composite = CompositeEvaluator([FakeEvaluator("e", {})])
        assert isinstance(composite, BaseEvaluator)
        assert composite.name == "composite"

    def test_with_real_custom_evaluator(self):
        composite = CompositeEvaluator([CustomEvaluator()])
        metrics = composite.evaluate("q", ["c1", "c2"], ["c2"])
        assert metrics["hit_rate"] == 1.0
        assert metrics["mrr"] == 0.5


# ---------------------------------------------------------------------------
# TUR2（39 号 TUR 规格）：judge 用量聚合（D8 承诺路径）
# ---------------------------------------------------------------------------


class _JudgeUsageEvaluator(FakeEvaluator):
    """FakeEvaluator + last_judge_usage 置位（模拟 RagasEvaluator TUS4 行为）。"""

    def __init__(self, name, metrics=None, error=None, judge_usage=None):
        super().__init__(name, metrics, error)
        self._judge_usage = judge_usage
        self.last_judge_usage: dict[str, int] | None = None

    def evaluate(self, query, retrieved_ids, golden_ids, *, top_k=None, trace=None, **kwargs):
        self.last_judge_usage = dict(self._judge_usage) if self._judge_usage else None
        return super().evaluate(query, retrieved_ids, golden_ids, top_k=top_k, trace=trace, **kwargs)


class TestJudgeUsageAggregation:
    def test_property_none_before_first_evaluate(self):
        assert CompositeEvaluator([FakeEvaluator("e", {"x": 1.0})]).last_judge_usage is None

    def test_aggregates_judge_usage_from_members(self):
        e1 = _JudgeUsageEvaluator(
            "ragas", {"faithfulness": 0.9}, judge_usage={"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}
        )
        e2 = _JudgeUsageEvaluator("ragas2", {"score": 1.0}, judge_usage={"total_tokens": 2})
        composite = CompositeEvaluator([e1, e2])
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_judge_usage == {
            "prompt_tokens": 3,
            "completion_tokens": 1,
            "total_tokens": 6,
        }

    def test_members_without_attribute_ignored(self):
        e1 = CustomEvaluator()  # 无 last_judge_usage 属性
        e2 = _JudgeUsageEvaluator("ragas", {}, judge_usage={"prompt_tokens": 6})
        composite = CompositeEvaluator([e1, e2])
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_judge_usage == {"prompt_tokens": 6}

    def test_no_member_reports_usage_is_none(self):
        composite = CompositeEvaluator(
            [_JudgeUsageEvaluator("ragas", {}, judge_usage=None), CustomEvaluator()]
        )
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_judge_usage is None

    def test_reset_each_call(self):
        evaluator = _JudgeUsageEvaluator("ragas", {}, judge_usage={"total_tokens": 4})
        composite = CompositeEvaluator([evaluator])
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_judge_usage == {"total_tokens": 4}
        evaluator._judge_usage = None  # 下一轮成员不再上报
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_judge_usage is None

    def test_failing_member_partial_usage_counted(self):
        """TUF4（D4）：失败成员的已计 judge 用量同样计入合计。

        既有断言预期变更（原 test_failing_member_contributes_nothing 断言失败
        成员不计）：D4 裁决「花掉的就是花掉的」，成员异常时其 last_judge_usage
        （本轮已计部分）照常聚合；「上一轮残留不计」的防护移由成员自身在
        evaluate 开头复位承担（RagasEvaluator 每题先置 None），组合层不再跳过
        失败成员。此 fake 每次 evaluate 先置位再抛错，99 即本轮已计部分。
        """
        bad = _JudgeUsageEvaluator(
            "bad", error=RuntimeError("boom"), judge_usage={"total_tokens": 99}
        )
        good = _JudgeUsageEvaluator("ragas", {"x": 1.0}, judge_usage={"total_tokens": 4})
        composite = CompositeEvaluator([bad, good])
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_errors == {"bad": "boom"}
        assert composite.last_judge_usage == {"total_tokens": 103}

    def test_failing_member_without_usage_contributes_nothing(self):
        """TUF4（D4）边界：失败成员本轮无已计用量（last_judge_usage 为 None）
        时不产生假键，仅存成员不计——合计仍只来自有值成员。"""
        bad = _JudgeUsageEvaluator("bad", error=RuntimeError("boom"), judge_usage=None)
        good = _JudgeUsageEvaluator("ragas", {"x": 1.0}, judge_usage={"total_tokens": 4})
        composite = CompositeEvaluator([bad, good])
        composite.evaluate("q", ["c1"], ["c1"])
        assert composite.last_errors == {"bad": "boom"}
        assert composite.last_judge_usage == {"total_tokens": 4}

    def test_real_ragas_member_judge_usage_reaches_composite(self):
        """真实 RagasEvaluator（注入 evaluate_fn + 鸭子类型 judge 适配器）经组合层
        上报 judge 用量——D8 承诺路径的聚合端。"""
        from observability.evaluation.ragas_evaluator import RagasEvaluator

        class _HookJudgeAdapter:
            """鸭子类型 judge：挂载累加器（set_usage_accumulator 协议）并记账。"""

            def __init__(self, usage):
                self._usage = usage
                self._accumulator = None

            def set_usage_accumulator(self, accumulator):
                self._accumulator = accumulator

            def call_judge(self):
                if self._accumulator is not None and self._usage:
                    self._accumulator.add(dict(self._usage))

        adapter = _HookJudgeAdapter({"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4})

        def evaluate_fn(**kwargs):
            adapter.call_judge()
            adapter.call_judge()
            return {"faithfulness": 0.9}

        ragas = RagasEvaluator(
            llm=adapter,
            metrics_fn=lambda: ["faithfulness"],
            evaluate_fn=evaluate_fn,
        )
        composite = CompositeEvaluator([ragas, CustomEvaluator()])
        composite.evaluate("q", ["c1"], ["c1"], answer="a")
        assert composite.last_judge_usage == {
            "prompt_tokens": 6,
            "completion_tokens": 2,
            "total_tokens": 8,
        }
