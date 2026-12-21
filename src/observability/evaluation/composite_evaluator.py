"""CompositeEvaluator（阶段 H2）。

组合多个 ``BaseEvaluator`` 并行执行并汇总结果：
- 构造期传入 evaluator 列表，或经 ``from_settings`` 按
  ``settings.evaluation.backends`` 由 ``EvaluatorFactory`` 批量创建。
- ``evaluate()`` 用线程池并行调用各 evaluator，指标合并为一个 dict。
- 指标名冲突时以 ``{evaluator_name}.{metric}`` 前缀消歧（确定性）。
- 单个 evaluator 异常隔离（降级），不阻断其余 evaluator，
  异常记录在 ``last_errors``（每次调用重置）。
- 聚合含 ``last_judge_usage`` 属性成员（如 RagasEvaluator）的 judge 用量，
  暴露同名 property 供 ``EvalRunner`` 统一读取（TUR2，D8 承诺路径）。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any, Sequence

from core.settings import Settings
from core.trace.token_usage import EXTENSION_TOKEN_KEYS, TOKEN_KEYS
from core.trace.trace_context import TraceContext
from libs.evaluator.base_evaluator import BaseEvaluator
from libs.evaluator.evaluator_factory import EvaluatorFactory

__all__ = ["CompositeEvaluator"]

#: 并行执行线程数上限。
_MAX_WORKERS = 4

#: judge 用量键的固定输出顺序（复用归一契约的 TOKEN_KEYS + 扩展键，TUF2/D3；
#: 其余键按首现顺序追加在后）。
_JUDGE_TOKEN_KEYS = (*TOKEN_KEYS, *EXTENSION_TOKEN_KEYS)


class CompositeEvaluator(BaseEvaluator):
    """组合评估器：多后端并行执行，metrics 合并汇总。"""

    def __init__(self, evaluators: Sequence[BaseEvaluator]) -> None:
        evaluators = list(evaluators)
        if not evaluators:
            raise ValueError("CompositeEvaluator requires at least one evaluator")
        if not all(isinstance(e, BaseEvaluator) for e in evaluators):
            raise TypeError("all evaluators must be BaseEvaluator instances")
        self.evaluators = evaluators
        #: 最近一次 evaluate 中各 evaluator 的异常（name -> error msg），逐次重置。
        self.last_errors: dict[str, str] = {}
        #: 最近一次 evaluate 中各成员 judge 用量合计（TUR2），逐次重置。
        self._last_judge_usage: dict[str, int] | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> "CompositeEvaluator":
        """按 ``settings.evaluation.backends`` 工厂批量创建并组合。"""
        return cls(EvaluatorFactory.create_from_settings(settings))

    @property
    def name(self) -> str:
        return "composite"

    @property
    def last_judge_usage(self) -> dict[str, int] | None:
        """最近一次 :meth:`evaluate` 各成员 judge 用量合计（TUR2，D8）。

        对含 ``last_judge_usage`` 属性的成员（如 RagasEvaluator）逐键求和；
        失败成员的已计部分同样计入（TUF4，D4：花掉的就是花掉的），无任何
        成员上报时为 ``None``。实例状态，与精排 ``last_token_usage`` / 路由
        ``last_usage`` 同先例（并发串线为台账 FU7 观察点，不在此处理）。
        """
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
        self.last_errors = {}
        self._last_judge_usage = None
        per_evaluator: dict[str, list[str]] = {}
        all_metrics: list[tuple[str, dict[str, Any]]] = []

        def run_one(evaluator: BaseEvaluator) -> tuple[str, dict[str, float] | None, str | None]:
            try:
                metrics = evaluator.evaluate(
                    query,
                    retrieved_ids,
                    golden_ids,
                    top_k=top_k,
                    trace=trace,
                    **kwargs,
                )
                return evaluator.name, dict(metrics), None
            except Exception as exc:  # 单 evaluator 降级不阻断。
                return evaluator.name, None, str(exc)

        if len(self.evaluators) == 1:
            results = [run_one(self.evaluators[0])]
        else:
            with ThreadPoolExecutor(max_workers=min(_MAX_WORKERS, len(self.evaluators))) as pool:
                results = list(pool.map(run_one, self.evaluators))

        for name, metrics, error in results:
            if error is not None:
                self.last_errors[name] = error
                per_evaluator[name] = []
                continue
            assert metrics is not None
            per_evaluator[name] = sorted(metrics)
            all_metrics.append((name, metrics))

        # judge 用量聚合（TUR2，D8）：并行执行已在 pool.map 处同步收齐，此刻
        # 读取各成员的 last_judge_usage 是安全的。失败成员的已计部分同样计入
        # （TUF4，D4）；「本轮不计的残留」由成员自身在 evaluate 开头复位规避
        # （RagasEvaluator 每题先置 None），组合层不再跳过失败成员。
        judge_sums: dict[str, int] = {}
        for evaluator in self.evaluators:
            usage = getattr(evaluator, "last_judge_usage", None)
            if not usage:
                continue
            for key, value in usage.items():
                try:
                    judge_sums[key] = judge_sums.get(key, 0) + int(value)
                except (TypeError, ValueError):
                    continue
        ordered_judge: dict[str, int] = {
            key: judge_sums[key] for key in _JUDGE_TOKEN_KEYS if key in judge_sums
        }
        for key, value in judge_sums.items():
            if key not in ordered_judge:
                ordered_judge[key] = value
        self._last_judge_usage = ordered_judge or None

        if trace is not None:
            trace.record_stage(
                "evaluation",
                method="composite_evaluator",
                details={
                    "evaluators": [e.name for e in self.evaluators],
                    "metrics_by_evaluator": per_evaluator,
                    "errors": dict(self.last_errors),
                },
            )

        # 两遍合并：跨 evaluator 重复出现的指标键统一加 "{name}." 前缀（对称消歧）。
        key_owners: dict[str, list[str]] = {}
        for name, keys in per_evaluator.items():
            for key in keys:
                key_owners.setdefault(key, []).append(name)

        merged: dict[str, float] = {}
        for name, metrics in all_metrics:
            for key, value in metrics.items():
                try:
                    value = float(value)
                except (TypeError, ValueError):
                    continue
                if len(key_owners.get(key, [])) > 1:
                    merged[f"{name}.{key}"] = value
                else:
                    merged[key] = value
        return merged
