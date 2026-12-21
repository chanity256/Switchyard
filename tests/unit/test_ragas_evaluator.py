"""RagasEvaluator 单元测试（阶段 H1）。

全部离线：注入 fake ``metrics_fn`` / ``evaluate_fn`` / LLM judge，
无需安装 ragas、无需网络。
"""

from __future__ import annotations

import re
import sys
from types import ModuleType
from typing import Any

import pytest

from core.trace.trace_context import TraceContext
from libs.evaluator.evaluator_factory import EvaluatorFactory
from observability.evaluation.ragas_evaluator import RAGAS_INSTALL_HINT, RagasEvaluator


def _fake_metrics() -> list[str]:
    return ["m_faithfulness", "m_answer_relevancy", "m_context_precision"]


def _make_evaluator(evaluate_fn=None, **ctor_kwargs):
    kwargs: dict[str, Any] = {"metrics_fn": _fake_metrics}
    if evaluate_fn is not None:
        kwargs["evaluate_fn"] = evaluate_fn
    kwargs.update(ctor_kwargs)
    return RagasEvaluator(**kwargs)


def _ok_evaluate(**kwargs):
    return {
        "faithfulness": 0.9,
        "answer_relevancy": 0.8,
        "context_precision": 1.0,
    }


class TestHappyPath:
    def test_returns_ragas_metrics_as_floats(self):
        evaluator = _make_evaluator(_ok_evaluate)
        metrics = evaluator.evaluate(
            "如何配置 Azure？",
            ["chunk_1", "chunk_2"],
            ["chunk_1"],
            answer="配置方法是……",
        )
        assert metrics == {
            "faithfulness": 0.9,
            "answer_relevancy": 0.8,
            "context_precision": 1.0,
        }
        assert all(isinstance(v, float) for v in metrics.values())

    def test_dataset_passed_to_evaluate_fn(self):
        # EV2 数据集契约升级：SingleTurnSample 字段名；golden chunk id 不再充当
        # 参考答案（reference 缺省 None），见 EVALUATION_RAGAS_SPEC §1.3 #1 / §4.2。
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {}

        evaluator = _make_evaluator(capture)
        evaluator.evaluate(
            "q",
            ["chunk_1", "chunk_2"],
            ["chunk_2"],
            answer="a",
            contexts=["ctx1", "ctx2"],
        )
        assert captured["dataset"] == {
            "user_input": "q",
            "response": "a",
            "contexts": ["ctx1", "ctx2"],
            "reference": None,
        }
        assert captured["metrics"] == _fake_metrics()

    def test_llm_and_embeddings_forwarded_when_provided(self):
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {}

        fake_llm = object()
        fake_emb = object()
        evaluator = _make_evaluator(capture, llm=fake_llm, embeddings=fake_emb)
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert captured["llm"] is fake_llm
        assert captured["embeddings"] is fake_emb

    def test_llm_absent_not_forwarded(self):
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {}

        evaluator = _make_evaluator(capture)
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert "llm" not in captured
        assert "embeddings" not in captured

    def test_contexts_default_fallback_to_retrieved_ids(self):
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {}

        evaluator = _make_evaluator(capture)
        evaluator.evaluate("q", ["c1", "c2"], ["c1"], answer="a")
        assert captured["dataset"]["contexts"] == ["c1", "c2"]

    def test_top_k_truncates_contexts(self):
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {}

        evaluator = _make_evaluator(capture)
        evaluator.evaluate(
            "q", ["c1", "c2", "c3"], ["c1"], answer="a", top_k=2
        )
        assert captured["dataset"]["contexts"] == ["c1", "c2"]

    def test_non_numeric_results_filtered(self):
        evaluator = _make_evaluator(
            lambda **kw: {"faithfulness": 0.5, "report": object(), "nan_like": "x"}
        )
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics == {"faithfulness": 0.5}

    def test_int_results_coerced_to_float(self):
        evaluator = _make_evaluator(lambda **kw: {"faithfulness": 1})
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics == {"faithfulness": 1.0}
        assert isinstance(metrics["faithfulness"], float)


class TestFailFast:
    def test_empty_query_type_error(self):
        evaluator = _make_evaluator(_ok_evaluate)
        with pytest.raises(TypeError):
            evaluator.evaluate("  ", ["c1"], ["c1"], answer="a")

    def test_non_str_query_type_error(self):
        evaluator = _make_evaluator(_ok_evaluate)
        with pytest.raises(TypeError):
            evaluator.evaluate(None, ["c1"], ["c1"], answer="a")  # type: ignore[arg-type]

    def test_non_list_retrieved_ids_type_error(self):
        evaluator = _make_evaluator(_ok_evaluate)
        with pytest.raises(TypeError):
            evaluator.evaluate("q", "c1", ["c1"], answer="a")  # type: ignore[arg-type]

    @pytest.mark.parametrize("answer", [None, "", "   "])
    def test_missing_answer_value_error(self, answer):
        evaluator = _make_evaluator(_ok_evaluate)
        with pytest.raises(ValueError, match="answer"):
            evaluator.evaluate("q", ["c1"], ["c1"], answer=answer)

    @pytest.mark.parametrize("contexts", ["ctx", ["ok", 1], [None]])
    def test_invalid_contexts_type_error(self, contexts):
        evaluator = _make_evaluator(_ok_evaluate)
        with pytest.raises(TypeError):
            evaluator.evaluate("q", ["c1"], ["c1"], answer="a", contexts=contexts)


class TestGracefulDegradation:
    def test_ragas_missing_raises_import_error_with_hint(self, monkeypatch):
        # 让 `from ragas import ...` 抛 ImportError（ragas 未安装场景）。
        monkeypatch.setitem(sys.modules, "ragas", None)
        monkeypatch.setitem(sys.modules, "ragas.metrics", None)
        evaluator = RagasEvaluator()  # 构造不触发导入。
        with pytest.raises(ImportError, match=re.escape(RAGAS_INSTALL_HINT)):
            evaluator.evaluate("q", ["c1"], ["c1"], answer="a")

    def test_importable_without_ragas_installed(self):
        # 模块导入与实例构造均不要求 ragas 已安装。
        evaluator = RagasEvaluator()
        assert evaluator.name == "ragas"


class TestTrace:
    def test_records_evaluation_stage(self):
        evaluator = _make_evaluator(_ok_evaluate)
        trace = TraceContext()
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a", trace=trace)
        stage = trace.get_stage("evaluation")
        assert stage is not None
        assert stage["method"] == "ragas_evaluator"
        assert "faithfulness" in stage["details"]["metrics"]
        assert stage["details"]["has_llm"] is False

    def test_no_trace_no_error(self):
        evaluator = _make_evaluator(_ok_evaluate)
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a", trace=None)
        assert "faithfulness" in metrics


class TestFactoryIntegration:
    def test_registered_as_ragas_backend(self):
        assert EvaluatorFactory.is_registered("ragas")

    def test_create_returns_ragas_evaluator(self):
        evaluator = EvaluatorFactory.create("ragas")
        assert isinstance(evaluator, RagasEvaluator)
        assert evaluator.name == "ragas"

    def test_create_forwards_kwargs(self):
        evaluator = EvaluatorFactory.create(
            "ragas", metrics_fn=_fake_metrics, evaluate_fn=_ok_evaluate
        )
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics["answer_relevancy"] == 0.8

    def test_available_backends_contains_ragas(self):
        assert "ragas" in EvaluatorFactory.available_backends()


# ---------------------------------------------------------------------------
# EV2（EVALUATION_RAGAS_SPEC）：expected_answer 参考答案 / NaN 过滤 / 预检探针
# ---------------------------------------------------------------------------


class _FakeEvaluationResult:
    """模拟 ``ragas.dataset_schema.EvaluationResult``：仅暴露 ``.scores``。"""

    def __init__(self, scores: list[dict[str, Any]]) -> None:
        self.scores = scores


def _install_ragas_metrics_stub(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """注入最小 ``ragas`` / ``ragas.metrics`` stub，驱动 D4 默认指标选择路径。"""
    f, ar, cp = object(), object(), object()

    class _LLMContextPrecisionWithoutReference:
        name = "llm_context_precision_without_reference"

    no_ref = _LLMContextPrecisionWithoutReference()
    metrics_mod = ModuleType("ragas.metrics")
    metrics_mod.faithfulness = f
    metrics_mod.answer_relevancy = ar
    metrics_mod.context_precision = cp
    metrics_mod.LLMContextPrecisionWithoutReference = _LLMContextPrecisionWithoutReference
    ragas_mod = ModuleType("ragas")
    ragas_mod.metrics = metrics_mod
    monkeypatch.setitem(sys.modules, "ragas", ragas_mod)
    monkeypatch.setitem(sys.modules, "ragas.metrics", metrics_mod)
    return {"faithfulness": f, "answer_relevancy": ar, "context_precision": cp, "no_ref": no_ref}


class TestExpectedAnswerContract:
    """D4 终裁：expected_answer 非空 → reference；缺失/空 → None 且不报错。"""

    def _capture(self, **evaluate_kwargs):
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {"faithfulness": 0.5}

        evaluator = _make_evaluator(capture)
        metrics = evaluator.evaluate(
            "q", ["c1"], ["golden_1"], answer="a", **evaluate_kwargs
        )
        return captured, metrics

    def test_expected_answer_forwarded_as_reference(self):
        captured, metrics = self._capture(expected_answer="RRF is a rank fusion method.")
        assert captured["dataset"]["reference"] == "RRF is a rank fusion method."
        assert metrics == {"faithfulness": 0.5}

    def test_expected_answer_absent_reference_none(self):
        captured, _ = self._capture()
        assert captured["dataset"]["reference"] is None

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_expected_answer_treated_as_absent(self, blank):
        captured, _ = self._capture(expected_answer=blank)
        assert captured["dataset"]["reference"] is None

    def test_non_str_expected_answer_type_error(self):
        evaluator = _make_evaluator(_ok_evaluate)
        with pytest.raises(TypeError, match="expected_answer"):
            evaluator.evaluate("q", ["c1"], ["c1"], answer="a", expected_answer=123)

    def test_trace_details_record_has_reference(self):
        captured_trace = TraceContext()

        def capture(**kwargs):
            return {"faithfulness": 0.5}

        evaluator = _make_evaluator(capture)
        evaluator.evaluate(
            "q", ["c1"], ["c1"], answer="a", expected_answer="ref", trace=captured_trace
        )
        stage = captured_trace.get_stage("evaluation")
        assert stage["details"]["has_reference"] is True


class TestDefaultMetricsSelection:
    """默认 metrics_fn 按 D4 依参考答案选指标；注入 metrics_fn 时保持零参契约。"""

    def test_default_with_reference_uses_three_metrics(self, monkeypatch):
        stub = _install_ragas_metrics_stub(monkeypatch)
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {}

        evaluator = RagasEvaluator(evaluate_fn=capture)  # metrics_fn 缺省 → D4 路径。
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a", expected_answer="ref")
        assert captured["metrics"] == [
            stub["faithfulness"],
            stub["answer_relevancy"],
            stub["context_precision"],
        ]

    def test_default_without_reference_downgrades_precision(self, monkeypatch):
        stub = _install_ragas_metrics_stub(monkeypatch)
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {}

        evaluator = RagasEvaluator(evaluate_fn=capture)
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        # 前两项为模块级单例（同一性成立）；无参考 metric 由生产代码每次新构造，
        # 按指标名比较（用户授权修正 2026-12-10，消除构造位置耦合）。
        assert captured["metrics"][0] is stub["faithfulness"]
        assert captured["metrics"][1] is stub["answer_relevancy"]
        assert captured["metrics"][2].name == stub["no_ref"].name

    def test_injected_metrics_fn_stays_zero_arg(self, monkeypatch):
        """注入 metrics_fn（H1 零参契约）不被 D4 路径改写。"""
        captured: dict[str, Any] = {}

        def capture(**kwargs):
            captured.update(kwargs)
            return {}

        evaluator = RagasEvaluator(metrics_fn=_fake_metrics, evaluate_fn=capture)
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a", expected_answer="ref")
        assert captured["metrics"] == _fake_metrics()


class TestFiniteFiltering:
    """EV2：NaN/±Inf 过滤与 EvaluationResult 提取。"""

    def test_nan_and_inf_values_filtered_from_dict(self):
        evaluator = _make_evaluator(
            lambda **kw: {"faithfulness": 0.5, "bad_nan": float("nan"), "bad_inf": float("inf")}
        )
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics == {"faithfulness": 0.5}

    def test_single_element_list_score_unwrapped(self):
        evaluator = _make_evaluator(lambda **kw: {"faithfulness": [0.85]})
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics == {"faithfulness": 0.85}

    def test_evaluation_result_scores_extracted(self):
        evaluator = _make_evaluator(
            lambda **kw: _FakeEvaluationResult([{"faithfulness": 0.9, "answer_relevancy": 0.8}])
        )
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics == {"faithfulness": 0.9, "answer_relevancy": 0.8}

    def test_evaluation_result_all_nan_raises_runtime_error(self):
        evaluator = _make_evaluator(
            lambda **kw: _FakeEvaluationResult([{"faithfulness": float("nan")}])
        )
        with pytest.raises(RuntimeError, match="no finite metrics"):
            evaluator.evaluate("q", ["c1"], ["c1"], answer="a")

    def test_dict_all_non_numeric_returns_empty_h1_semantics(self):
        """注入路径（dict stub）全空返回 {}，保持 H1 既有语义不抛错。"""
        evaluator = _make_evaluator(lambda **kw: {"report": object(), "text": "x"})
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics == {}


class TestIsRagasAvailable:
    def test_returns_false_when_not_installed(self, monkeypatch):
        import importlib.util

        from observability.evaluation import ragas_evaluator

        monkeypatch.setattr(importlib.util, "find_spec", lambda name: None)
        assert ragas_evaluator.is_ragas_available() is False

    def test_returns_true_when_installed(self, monkeypatch):
        import importlib.util

        from observability.evaluation import ragas_evaluator

        monkeypatch.setattr(importlib.util, "find_spec", lambda name: object())
        assert ragas_evaluator.is_ragas_available() is True


# ---------------------------------------------------------------------------
# TUS4（TOKEN_USAGE_STATS_SPEC G4/D8）：judge 用量累加与 details 只增键
# ---------------------------------------------------------------------------


class TestJudgeTokenUsage:
    def _adapters(self, monkeypatch):
        """经真实桥接工厂构造 judge 适配器（ragas 基类用 stub 替身）。"""
        from observability.evaluation.ragas_adapters import (
            build_ragas_embeddings,
            build_ragas_llm,
        )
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
        return llm_adapter, emb_adapter, FakePromptValue

    def test_judge_usage_accumulated_into_trace_details(self, monkeypatch):
        llm_adapter, emb_adapter, prompt_value = self._adapters(monkeypatch)

        def evaluate_fn(**kwargs):
            llm_adapter.generate_text(prompt_value("judge prompt"), n=2)
            emb_adapter.embed_documents(["a", "bb"])
            return {"faithfulness": 0.5}

        evaluator = _make_evaluator(evaluate_fn, llm=llm_adapter, embeddings=emb_adapter)
        trace = TraceContext()
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a", trace=trace)
        assert metrics == {"faithfulness": 0.5}
        stage = trace.get_stage("evaluation")
        # judge LLM 2 次（3/1/4 each）+ embedding 1 次（total 2）合并（D6 缺失语义）。
        assert stage["details"]["token_usage"] == {
            "judge": {
                "calls": 3,
                "calls_with_usage": 3,
                "prompt_tokens": 6,
                "completion_tokens": 2,
                "total_tokens": 10,
            }
        }
        assert evaluator.last_judge_usage == {
            "prompt_tokens": 6,
            "completion_tokens": 2,
            "total_tokens": 10,
        }

    def test_generation_token_usage_written_to_details_and_not_forwarded(self):
        captured: dict[str, Any] = {}

        def evaluate_fn(**kwargs):
            captured.update(kwargs)
            return {"faithfulness": 0.5}

        evaluator = _make_evaluator(evaluate_fn)
        trace = TraceContext()
        evaluator.evaluate(
            "q",
            ["c1"],
            ["c1"],
            answer="a",
            trace=trace,
            generation_token_usage={"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
        )
        stage = trace.get_stage("evaluation")
        assert stage["details"]["token_usage"] == {
            "generation": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6}
        }
        # generation_token_usage 仅供 details，不流入 evaluate_fn。
        assert "generation_token_usage" not in captured
        assert evaluator.last_judge_usage is None  # 无 judge 钩子 → 无 judge 用量

    def test_details_without_usage_matches_baseline_keys(self):
        """无任何用量：evaluation 阶段 details 与基线四键逐键一致（D6 不出键）。"""
        evaluator = _make_evaluator(_ok_evaluate)
        trace = TraceContext()
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a", trace=trace)
        stage = trace.get_stage("evaluation")
        assert set(stage["details"].keys()) == {"metrics", "contexts", "has_llm", "has_reference"}

    def test_concurrent_judge_accumulation_deterministic(self, monkeypatch):
        """evaluate_fn 驱动适配器并发（asyncio.to_thread）调用，累加结果确定。"""
        import asyncio

        llm_adapter, emb_adapter, prompt_value = self._adapters(monkeypatch)

        def evaluate_fn(**kwargs):
            async def drive():
                await asyncio.gather(
                    *(llm_adapter.agenerate_text(prompt_value(f"p{i}"), n=2) for i in range(10)),
                    *(emb_adapter.aembed_documents(["x"]) for _ in range(10)),
                )

            asyncio.run(drive())
            return {"faithfulness": 1.0}

        evaluator = _make_evaluator(evaluate_fn, llm=llm_adapter, embeddings=emb_adapter)
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        # llm 20 次 ×(3,1,4) + embedding 10 次 ×(total 2)。
        assert evaluator.last_judge_usage == {
            "prompt_tokens": 60,
            "completion_tokens": 20,
            "total_tokens": 100,
        }

    def test_accumulators_detached_after_evaluate(self, monkeypatch):
        llm_adapter, emb_adapter, prompt_value = self._adapters(monkeypatch)
        evaluator = _make_evaluator(
            lambda **kw: {"faithfulness": 0.5}, llm=llm_adapter, embeddings=emb_adapter
        )
        evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert llm_adapter._usage_accumulator is None
        assert emb_adapter._usage_accumulator is None
        # 复位后适配器外呼不再落入本题累加器（无残留串题）。
        llm_adapter.generate_text(prompt_value("after"))
        assert llm_adapter._usage_accumulator is None

    def test_last_judge_usage_partial_after_failure(self, monkeypatch):
        """TUF4（D4）：评估中途失败时 last_judge_usage 为累加器已计部分。

        既有断言预期变更（原 test_last_judge_usage_none_after_failure 断言失败
        后为 None）：D4 裁决「花掉的就是花掉的」，已计部分不得丢弃；累加器
        复位（detach）语义不变。
        """
        llm_adapter, _, prompt_value = self._adapters(monkeypatch)

        def evaluate_fn(**kwargs):
            llm_adapter.generate_text(prompt_value("p"))
            raise RuntimeError("judge exploded")

        evaluator = _make_evaluator(evaluate_fn, llm=llm_adapter)
        with pytest.raises(RuntimeError, match="judge exploded"):
            evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        # 失败前那一次调用已计入（3/1/4）；异常本身不计调用。
        assert evaluator.last_judge_usage == {
            "prompt_tokens": 3,
            "completion_tokens": 1,
            "total_tokens": 4,
        }
        assert llm_adapter._usage_accumulator is None  # finally 复位

    def test_last_judge_usage_none_after_failure_without_judge_calls(self, monkeypatch):
        """TUF4（D4）边界：失败前没有任何 judge 调用时 last_judge_usage 为 None。

        累加器全程无调用 → 合并为 None，与成功路径「无用量不出键」一致。
        """
        llm_adapter, _, _prompt_value = self._adapters(monkeypatch)

        def evaluate_fn(**kwargs):
            raise RuntimeError("judge exploded before any call")

        evaluator = _make_evaluator(evaluate_fn, llm=llm_adapter)
        with pytest.raises(RuntimeError, match="judge exploded"):
            evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert evaluator.last_judge_usage is None
        assert llm_adapter._usage_accumulator is None

    def test_no_accumulator_hook_zero_impact(self):
        """无 set_usage_accumulator 钩子的注入对象（fake judge）：行为零变化。"""
        evaluator = _make_evaluator(_ok_evaluate, llm=object(), embeddings=object())
        metrics = evaluator.evaluate("q", ["c1"], ["c1"], answer="a")
        assert metrics["faithfulness"] == 0.9
        assert evaluator.last_judge_usage is None

    def test_embed_query_fallback_failure_not_counted(self, monkeypatch):
        """TUR5：embed_query 鸭子类型回退路径中替身 embed_one 抛错时不计 calls。

        38 号 §3.2「失败的调用（异常、无响应）不计入 calls」；计数必须发生在
        embed_one 成功返回之后，与 embed_documents / embed_with_usage 路径同构。
        """

        class _ExplodingOneShotEmbedding:
            def embed(self, texts, *, trace=None, **kwargs):
                return [[0.0, 1.0] for _ in texts]

            def embed_one(self, text, *, trace=None, **kwargs):
                raise RuntimeError("embed backend exploded")

        from core.trace.token_usage import UsageAccumulator
        from observability.evaluation.ragas_adapters import build_ragas_embeddings
        from tests.unit.test_ragas_adapters import _install_ragas_stubs

        _install_ragas_stubs(monkeypatch)
        acc = UsageAccumulator()
        adapter = build_ragas_embeddings(_ExplodingOneShotEmbedding(), acc)  # type: ignore[arg-type]
        with pytest.raises(RuntimeError, match="embed backend exploded"):
            adapter.embed_query("q")
        # 抛错调用未计数：无任何调用 → to_details 返回 None（D6 不出键）。
        assert acc.to_details() is None

    def test_embed_query_fallback_success_counts_calls(self, monkeypatch):
        """TUR5：embed_query 鸭子类型回退路径中替身 embed_one 成功后照常计 calls（D6）。"""

        class _OneShotEmbedding:
            def embed(self, texts, *, trace=None, **kwargs):
                return [[0.0, 1.0] for _ in texts]

            def embed_one(self, text, *, trace=None, **kwargs):
                return [float(len(text)), 1.0]

        from core.trace.token_usage import UsageAccumulator
        from observability.evaluation.ragas_adapters import build_ragas_embeddings
        from tests.unit.test_ragas_adapters import _install_ragas_stubs

        _install_ragas_stubs(monkeypatch)
        acc = UsageAccumulator()
        adapter = build_ragas_embeddings(_OneShotEmbedding(), acc)  # type: ignore[arg-type]
        assert adapter.embed_query("abc") == [3.0, 1.0]
        # 成功调用照常计数、无用量（D6：只写两个计数键）。
        assert acc.to_details() == {"calls": 1, "calls_with_usage": 0}
