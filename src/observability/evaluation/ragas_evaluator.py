"""RagasEvaluator（阶段 H1；EV 系列 EVALUATION_RAGAS_SPEC EV2 真实契约修复）。

封装 Ragas 评估框架，实现 ``BaseEvaluator`` 接口，提供 RAG 生成质量指标：
- ``faithfulness``：答案对上下文的忠实度。
- ``answer_relevancy``：答案与问题的相关性。
- ``context_precision``：上下文排序质量（有参考）/
  ``llm_context_precision_without_reference``（无参考降级，D4 终裁）。

设计要点：
- **优雅降级**：Ragas 未安装时不阻断导入，仅在真正执行评估时
  抛出带安装提示的 ``ImportError``；:func:`is_ragas_available` 供装配层
  预检（EV4），``find_spec`` 轻量探测不触发重型导入。
- **可注入**：``metrics_fn`` / ``evaluate_fn`` / LLM judge 均可注入，
  单元测试无需安装 ragas、无需真实网络。
- **参考答案口径（D4）**：``expected_answer`` 非空时作为 ``reference``
  传入并启用有参考三指标；缺失或为空时**绝不把 ``golden_ids`` 充当参考
  答案**（EV2 修正：chunk id 不是文本答案），降级为无参考指标集。
- **数据集契约（EV2，ragas 0.4.4 实测）**：统一结构化单样本 dict
  （``user_input`` / ``response`` / ``contexts`` / ``reference``）；
  默认 ``evaluate_fn`` 将其转换为 ``EvaluationDataset([SingleTurnSample])``
  后调 ``ragas.evaluate``，结果类为 ``ragas.dataset_schema.EvaluationResult``
  （取 ``.scores``）。
- **NaN 过滤（EV2）**：``raise_exceptions=False`` 下 judge 解析失败会产出
  全 ``NaN`` scores（EV0 冒烟实证），统一经 ``math.isfinite`` 过滤；
  默认路径全部过滤为空时抛可读 ``RuntimeError``，避免静默空指标拉低聚合。
"""

from __future__ import annotations

import importlib.util
import math
from collections.abc import Mapping
from typing import Any, Callable, Sequence

from core.trace.token_usage import EXTENSION_TOKEN_KEYS, TOKEN_KEYS, TokenUsage, UsageAccumulator
from core.trace.trace_context import TraceContext
from libs.evaluator.base_evaluator import BaseEvaluator

__all__ = ["RAGAS_INSTALL_HINT", "RagasEvaluator", "is_ragas_available"]

RAGAS_INSTALL_HINT = 'pip install -e ".[eval]"'

#: 累加器 details 合并时的键序（对齐 token_usage 归一契约，TUS4；
#: 扩展口径键追加在三项之后，TUF2/D3）。
_USAGE_DETAILS_KEY_ORDER = (
    "calls",
    "calls_with_usage",
    *TOKEN_KEYS,
    *EXTENSION_TOKEN_KEYS,
)


def _merge_judge_details(accumulators: list[UsageAccumulator]) -> dict[str, int] | None:
    """合并多个 judge 累加器的 details；全部无调用时返回 ``None``（D6 不出键）。"""
    details_list = [d for d in (acc.to_details() for acc in accumulators) if d]
    if not details_list:
        return None
    merged: dict[str, int] = {}
    for key in _USAGE_DETAILS_KEY_ORDER:
        values = [d[key] for d in details_list if key in d]
        if values:
            merged[key] = sum(values)
    return merged


def is_ragas_available() -> bool:
    """轻量探测 ragas 是否已安装（``find_spec``，不触发重型导入）。"""
    try:
        return importlib.util.find_spec("ragas") is not None
    except (ImportError, ValueError):  # pragma: no cover - 异常命名空间场景
        return False


def _default_metrics_fn(has_reference: bool) -> list[Any]:
    """按 D4 终裁返回指标对象列表（延迟导入 ragas.metrics）。

    Args:
        has_reference: 是否提供了非空参考答案（``expected_answer``）。

    Raises:
        ImportError: ragas 未安装。
    """
    hint = f"ragas is not installed. install it with `{RAGAS_INSTALL_HINT}` to use the ragas evaluator backend."
    try:
        from ragas.metrics import answer_relevancy, context_precision, faithfulness
    except ImportError as exc:
        raise ImportError(f"{hint} ({exc})") from exc
    if has_reference:
        return [faithfulness, answer_relevancy, context_precision]
    try:
        from ragas.metrics import LLMContextPrecisionWithoutReference
    except ImportError as exc:
        raise ImportError(f"{hint} ({exc})") from exc
    return [faithfulness, answer_relevancy, LLMContextPrecisionWithoutReference()]


def _default_evaluate_fn(**kwargs: Any) -> Any:
    """默认评估执行：结构化单样本 dict → ``EvaluationDataset`` → ``ragas.evaluate``。

    Raises:
        ImportError: ragas 未安装。
    """
    try:
        from ragas import EvaluationDataset, evaluate
        from ragas.dataset_schema import SingleTurnSample
    except ImportError as exc:
        raise ImportError(
            f"ragas is not installed: {exc}. install it with `{RAGAS_INSTALL_HINT}` "
            "to use the ragas evaluator backend."
        ) from exc
    sample: dict[str, Any] = kwargs["dataset"]
    dataset = EvaluationDataset(
        [
            SingleTurnSample(
                user_input=sample["user_input"],
                response=sample["response"],
                retrieved_contexts=list(sample["contexts"]),
                reference=sample.get("reference") or None,
            )
        ]
    )
    call_kwargs = {k: v for k, v in kwargs.items() if k != "dataset"}
    return evaluate(dataset, **call_kwargs)


def _finite_float(value: Any) -> float | None:
    """把指标值规约为有限 ``float``；非数值 / ``NaN`` / ``±Inf`` 返回 ``None``。"""
    if isinstance(value, (list, tuple)) and len(value) == 1:
        value = value[0]  # ragas 单元素列表分数（如 [0.85]）解包。
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


class RagasEvaluator(BaseEvaluator):
    """Ragas 框架适配器：faithfulness / answer_relevancy / context_precision。"""

    def __init__(
        self,
        *,
        llm: Any | None = None,
        embeddings: Any | None = None,
        metrics_fn: Callable[[], list[Any]] | None = None,
        evaluate_fn: Callable[..., Any] | None = None,
    ) -> None:
        """
        Args:
            llm: Ragas 评估用的 LLM judge（可注入 fake/桥接适配器）。
            embeddings: 可选 embeddings（``answer_relevancy`` 需要；D3-a 经
                ``build_ragas_embeddings`` 桥接项目后端）。
            metrics_fn: 返回指标列表的零参可调用（注入时关闭 D4 按参考降级，
                保持 H1 既有契约）；缺省走 :func:`_default_metrics_fn`。
            evaluate_fn: 执行评估的可调用（缺省延迟导入 ragas.evaluate）。
        """
        self._llm = llm
        self._embeddings = embeddings
        self._using_default_metrics = metrics_fn is None
        self._metrics_fn = metrics_fn or _default_metrics_fn
        self._evaluate_fn = evaluate_fn or _default_evaluate_fn
        # judge 用量（TUS4，D8）：最近一次 evaluate 的 judge LLM+Embedding 归一
        # 合计；失败或未挂载累加器时为 None。实例状态，与精排 last_token_usage
        # 同先例（R3）；EvalRunner 逐题读取后写入 QueryEvalResult.token_usage.judge。
        self._last_judge_usage: TokenUsage | None = None

    @property
    def name(self) -> str:
        return "ragas"

    @property
    def last_judge_usage(self) -> TokenUsage | None:
        """最近一次 :meth:`evaluate` 的 judge 用量（归一 TokenUsage，TUS4）。"""
        return self._last_judge_usage

    def evaluate(
        self,
        query: str,
        retrieved_ids: Sequence[str],
        golden_ids: Sequence[str],
        *,
        top_k: int | None = None,
        trace: TraceContext | None = None,
        **kwargs: Any,
    ) -> dict[str, float]:
        """计算单条 query 的 Ragas 生成质量指标。

        Args:
            query: 用户查询。
            retrieved_ids: 检索返回的候选 id 列表（仅用于 contexts 降级回退）。
            golden_ids: 标准 chunk id 列表（**不**充当参考答案，EV2 语义修正）。
            top_k: 可选截断（作用于 contexts）。
            answer: 生成答案（Ragas 指标必需），经 kwargs 传入。
            contexts: 检索上下文文本列表，缺省回退为 ``retrieved_ids``（降级语义）。
            expected_answer: 可选参考答案文本（题集 ``expected_answer``）；非空时
                启用有参考三指标，缺失/空时降级无参考指标集（D4）。
            trace: 可选 TraceContext，打点 ``evaluation`` 阶段。

        Returns:
            形如 ``{"faithfulness": 0.9, "answer_relevancy": 0.8,
            "context_precision": 1.0}`` 的有限 float 指标字典。

        Raises:
            TypeError/ValueError: 参数非法。
            RuntimeError: 默认路径下全部指标 ``NaN``/失败被过滤为空。
            ImportError: ragas 未安装（默认指标/执行路径）。
        """
        if not isinstance(query, str) or not query.strip():
            raise TypeError("query must be a non-empty string")
        if not isinstance(retrieved_ids, (list, tuple)):
            raise TypeError("retrieved_ids must be a list of ids")

        answer = kwargs.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError(
                "ragas metrics require a non-empty 'answer' kwarg "
                "(the generated answer being evaluated)"
            )

        expected_answer = kwargs.get("expected_answer")
        if expected_answer is not None and not isinstance(expected_answer, str):
            raise TypeError(
                f"expected_answer must be a string or None, got {type(expected_answer).__name__}"
            )
        has_reference = bool(expected_answer and expected_answer.strip())

        contexts = kwargs.get("contexts")
        if contexts is None:
            contexts = list(retrieved_ids)  # 降级：以 id 充当上下文。
        if not isinstance(contexts, (list, tuple)) or not all(isinstance(c, str) for c in contexts):
            raise TypeError("contexts must be a list of strings")

        considered_contexts = list(contexts[:top_k] if top_k is not None else contexts)

        # 统一结构化单样本契约：注入 evaluate_fn 直接消费；默认路径转 SingleTurnSample。
        # ground_truth 语义修正（EV2）：golden chunk id 不再进入数据集。
        sample: dict[str, Any] = {
            "user_input": query,
            "response": answer,
            "contexts": considered_contexts,
            "reference": expected_answer if has_reference else None,
        }

        if self._using_default_metrics:
            metrics_list = _default_metrics_fn(has_reference)
        else:
            metrics_list = self._metrics_fn()  # type: ignore[call-arg]  # H1 零参契约。

        eval_kwargs: dict[str, Any] = {"dataset": sample, "metrics": metrics_list}
        if self._llm is not None:
            eval_kwargs["llm"] = self._llm
        if self._embeddings is not None:
            eval_kwargs["embeddings"] = self._embeddings

        # judge 用量累加（TUS4，G4/D8）：每题新建累加器，经 set_usage_accumulator
        # 钩子挂到桥接适配器（duck-typing：fake/注入对象无钩子时零影响）；适配器
        # 内部经 asyncio.to_thread 并发调用，累加器自身加锁。结束后复位并合并。
        judge_accumulators: list[UsageAccumulator] = []
        tracked_adapters: list[Any] = []
        for judge in (self._llm, self._embeddings):
            if judge is not None and callable(getattr(judge, "set_usage_accumulator", None)):
                accumulator = UsageAccumulator()
                judge.set_usage_accumulator(accumulator)  # type: ignore[attr-defined]
                judge_accumulators.append(accumulator)
                tracked_adapters.append(judge)

        self._last_judge_usage = None
        try:
            raw = self._evaluate_fn(**eval_kwargs) or {}
            metrics = self._extract_metrics(raw)
        finally:
            # 已计 judge 用量的取出移入 finally（TUF4，D4）：评估中途失败时，
            # 累加器里已计的部分用量同样取出（花掉的就是花掉的）；累加器全程
            # 无调用时合并为 None，与成功路径一致。
            judge_details = _merge_judge_details(judge_accumulators)
            if judge_details is not None:
                self._last_judge_usage = {
                    key: judge_details[key]
                    for key in (*TOKEN_KEYS, *EXTENSION_TOKEN_KEYS)
                    if key in judge_details
                }
            for adapter in tracked_adapters:
                adapter.set_usage_accumulator(None)  # type: ignore[attr-defined]

        if trace is not None:
            details: dict[str, Any] = {
                "metrics": sorted(metrics),
                "contexts": len(considered_contexts),
                "has_llm": self._llm is not None,
                "has_reference": has_reference,
            }
            # token_usage（D8）：generation 由运行器经 kwargs 传入；judge 为本题
            # judge LLM+Embedding 累加合计。只增键；两侧皆无值时整键不写（D6）。
            token_usage: dict[str, Any] = {}
            generation_usage = kwargs.get("generation_token_usage")
            if isinstance(generation_usage, Mapping) and generation_usage:
                token_usage["generation"] = dict(generation_usage)
            if judge_details is not None:
                token_usage["judge"] = dict(judge_details)
            if token_usage:
                details["token_usage"] = token_usage
            trace.record_stage(
                "evaluation",
                method="ragas_evaluator",
                details=details,
            )
        return metrics

    @staticmethod
    def _extract_metrics(raw: Any) -> dict[str, float]:
        """从注入 dict 或 ragas ``EvaluationResult`` 提取有限 float 指标。

        - dict 形态（注入路径，含单测 stub）：过滤非数值 / ``NaN`` / ``±Inf``；
          全空返回 ``{}``（H1 既有语义，不抛错）。
        - ``EvaluationResult`` 形态（默认路径）：取 ``.scores`` 首行；全部被过滤
          时抛 ``RuntimeError``（EV2：避免静默空指标被误算为成功）。
        """
        if isinstance(raw, dict):
            return RagasEvaluator._filter_finite(raw)

        scores = getattr(raw, "scores", None)
        if scores is None:
            return RagasEvaluator._filter_finite(dict(raw) if isinstance(raw, dict) else {})
        row = scores[0] if scores else {}
        metrics = RagasEvaluator._filter_finite(dict(row))
        if not metrics:
            raise RuntimeError(
                "ragas evaluation produced no finite metrics (all NaN or judge failures); "
                "check the judge LLM/embeddings configuration and ragas installation"
            )
        return metrics

    @staticmethod
    def _filter_finite(row: dict[Any, Any]) -> dict[str, float]:
        metrics: dict[str, float] = {}
        for key, value in row.items():
            finite = _finite_float(value)
            if finite is not None:
                metrics[str(key)] = finite
        return metrics
