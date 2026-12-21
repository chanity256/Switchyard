"""EvalRunner（阶段 H3；EV 系列 EVALUATION_RAGAS_SPEC EV3 答案生成链路）。

读取 golden test set（JSON），逐条驱动 ``HybridSearch`` 检索，
用 ``BaseEvaluator``（默认 ``CustomEvaluator``）计算指标，聚合为
``EvalReport``。

golden test set 格式（spec H3；EV3 增补可选 ``expected_answer``）::

    {
      "test_cases": [
        {
          "query": "如何配置 Azure OpenAI？",
          "expected_chunk_ids": ["chunk_abc_001", "chunk_abc_002"],
          "expected_sources": ["config_guide.pdf"],
          "expected_answer": "基于原文人工核对的参考答案（可选，RAGAS reference）"
        }
      ]
    }

设计要点：
- ``hybrid_search`` / ``evaluator`` / ``answer_generator`` 可注入（离线单测
  fake 检索栈）；缺省按 ``Settings`` 创建 ``HybridSearch`` 与
  ``CustomEvaluator``，``answer_generator`` 缺省 ``None``（custom 路径零
  LLM、零 token，行为与 H3 基线逐字节一致）。
- **答案生成链路（EV3）**：装配了 ``answer_generator`` 时，先检索、再经
  ``AnswerGenerator`` 生成答案并把真原文 ``contexts`` 一并传给评估器
  （RAGAS 生成质量指标需要）；空检索短路（不调 LLM，答案为固定未命中文案）。
- 单条 query 异常记录 error 后继续，不中断整批评估；**评估阶段失败保留
  已检索到的 ``retrieved_ids``（及已生成的 ``answer``）**，仅检索本身失败
  才置空 ``retrieved_ids``（EV3 容错修正）。
- 报告聚合：逐指标取均值（hit_rate / mrr / hit_at_k 等数值指标），
  附 per-query 明细（retrieved_ids / golden_ids / metrics / error / answer）。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from core.chat.answer_generator import NOT_FOUND_MESSAGE
from core.query_engine.hybrid_search import HybridSearch, HybridSearchError
from core.settings import Settings
from core.trace.token_usage import EXTENSION_TOKEN_KEYS, TOKEN_KEYS
from core.trace.trace_context import TRACE_TYPE_QUERY, TraceContext
from libs.evaluator.base_evaluator import BaseEvaluator
from libs.evaluator.custom_evaluator import CustomEvaluator
from observability.evaluation.composite_evaluator import CompositeEvaluator
from observability.logger import get_logger

__all__ = ["EvalRunner", "EvalReport", "QueryEvalResult", "GoldenTestCase"]

logger = get_logger(__name__)


@dataclass
class GoldenTestCase:
    """单条黄金测试用例。

    ``expected_answer``（EV3，可选）：基于原文人工核对的参考答案文本，
    作 RAGAS ``reference``（D4/D5 终裁）；缺失时 RAGAS 走无参考指标降级。
    """

    query: str
    expected_chunk_ids: list[str]
    expected_sources: list[str] = field(default_factory=list)
    expected_answer: str | None = None


@dataclass
class QueryEvalResult:
    """单条 query 的评估明细。

    ``answer``（EV3，可选）：装配答案生成时本条生成的答案文本；未装配时为
    ``None`` 且 ``to_dict()`` 不产出该键（保持 H3 既有 5 键契约）。

    ``token_usage``（TUS4，D8，可选）：``{"generation": TokenUsage, "judge":
    TokenUsage}``，只含实际有值的子键；无任何用量时为 ``None`` 且
    ``to_dict()`` 不产出该键（沿用 ``answer`` 条件键先例）。评估失败的条目
    同样携带已在手的用量（TUF4，D4：generation 已花的部分 + judge 已计
    部分），整批合计计入。
    """

    query: str
    retrieved_ids: list[str]
    expected_chunk_ids: list[str]
    metrics: dict[str, float]
    error: str | None = None
    answer: str | None = None
    token_usage: dict[str, dict[str, int]] | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "query": self.query,
            "retrieved_ids": list(self.retrieved_ids),
            "expected_chunk_ids": list(self.expected_chunk_ids),
            "metrics": dict(self.metrics),
            "error": self.error,
        }
        if self.answer is not None:
            data["answer"] = self.answer
        if self.token_usage is not None:
            data["token_usage"] = {k: dict(v) for k, v in self.token_usage.items()}
        return data


@dataclass
class EvalReport:
    """整批评估报告：聚合指标 + 逐 query 明细。

    ``token_usage``（TUS4，D8，可选）：逐条 ``token_usage`` 的整批合计
    （generation 与 judge 分列求和）；全部条目均无用量时为 ``None`` 且
    ``to_dict()`` 不产出该键。
    """

    total: int
    evaluated: int
    failed: int
    metrics: dict[str, float]
    per_query: list[QueryEvalResult]
    token_usage: dict[str, dict[str, int]] | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "total": self.total,
            "evaluated": self.evaluated,
            "failed": self.failed,
            "metrics": dict(self.metrics),
            "per_query": [q.to_dict() for q in self.per_query],
        }
        if self.token_usage is not None:
            data["token_usage"] = {k: dict(v) for k, v in self.token_usage.items()}
        return data


def _aggregate_token_usage(
    per_query: list[QueryEvalResult],
) -> dict[str, dict[str, int]] | None:
    """整批 token 用量合计（TUS4，D8）：generation / judge 分列逐键求和。

    键序按归一契约固定（三项在前、扩展键在后，TUF2/D3 单一事实源）；
    全部条目无用量时返回 ``None``。
    """
    sums: dict[str, dict[str, int]] = {}
    for result in per_query:
        if not result.token_usage:
            continue
        for kind, usage in result.token_usage.items():
            bucket = sums.setdefault(kind, {})
            for key, value in usage.items():
                bucket[key] = bucket.get(key, 0) + int(value)
    if not sums:
        return None
    ordered: dict[str, dict[str, int]] = {}
    for kind in ("generation", "judge"):
        if kind in sums:
            ordered[kind] = {
                key: sums[kind][key]
                for key in (*TOKEN_KEYS, *EXTENSION_TOKEN_KEYS)
                if key in sums[kind]
            }
    # 防御：未来新增 kind 不丢数据（按首现顺序追加在固定两类之后）。
    for kind, bucket in sums.items():
        if kind not in ordered:
            ordered[kind] = dict(bucket)
    return ordered


def _case_token_usage(
    generation_usage: Mapping[str, int] | None,
    judge_usage: Mapping[str, int] | None,
) -> dict[str, dict[str, int]] | None:
    """单条 query 的 token_usage（TUS4，D8）：只含有值的子键，全空返回 ``None``。"""
    token_usage: dict[str, dict[str, int]] = {}
    if generation_usage:
        token_usage["generation"] = dict(generation_usage)
    if judge_usage:
        token_usage["judge"] = dict(judge_usage)
    return token_usage or None


def load_golden_test_set(path: str | Path) -> list[GoldenTestCase]:
    """读取并校验 golden test set JSON。"""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = data.get("test_cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError(
            f"golden test set {path!r} must contain a non-empty 'test_cases' list"
        )
    parsed: list[GoldenTestCase] = []
    for i, case in enumerate(cases):
        if not isinstance(case, dict):
            raise ValueError(f"test_cases[{i}] must be an object, got {type(case).__name__}")
        query = case.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"test_cases[{i}].query must be a non-empty string")
        expected = case.get("expected_chunk_ids")
        if not isinstance(expected, list) or not all(isinstance(c, str) for c in expected):
            raise ValueError(
                f"test_cases[{i}].expected_chunk_ids must be a list of strings"
            )
        sources = case.get("expected_sources", [])
        if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
            raise ValueError(f"test_cases[{i}].expected_sources must be a list of strings")
        expected_answer = case.get("expected_answer")
        if expected_answer is not None and not isinstance(expected_answer, str):
            raise ValueError(f"test_cases[{i}].expected_answer must be a string or null")
        parsed.append(
            GoldenTestCase(
                query=query,
                expected_chunk_ids=expected,
                expected_sources=sources,
                expected_answer=expected_answer,
            )
        )
    return parsed


class EvalRunner:
    """评估执行器：golden set → HybridSearch → evaluator → EvalReport。"""

    def __init__(
        self,
        settings: Settings,
        hybrid_search: HybridSearch | None = None,
        evaluator: BaseEvaluator | None = None,
        *,
        answer_generator: Any | None = None,
    ) -> None:
        # 注入判定必须 is not None（对齐 C14 纪律）。
        self._settings = settings
        self._hybrid_search = hybrid_search if hybrid_search is not None else HybridSearch(settings)
        self._evaluator = evaluator if evaluator is not None else CustomEvaluator()
        # 答案生成器（EV3）：缺省 None（custom/离线路径零 LLM、零 token）；
        # ragas 路径由装配层（EV4 共享装配）注入 AnswerGenerator。
        self._answer_generator = answer_generator

    @property
    def hybrid_search(self) -> HybridSearch:
        return self._hybrid_search

    @property
    def evaluator(self) -> BaseEvaluator:
        return self._evaluator

    @property
    def answer_generator(self) -> Any | None:
        return self._answer_generator

    def run(
        self,
        test_set_path: str | Path,
        *,
        top_k: int | None = None,
        filters: dict[str, Any] | None = None,
    ) -> EvalReport:
        """运行整批评估并返回报告。

        单条 query 检索/评估异常记录 error 后继续，不中断批次。
        """
        cases = load_golden_test_set(test_set_path)
        per_query: list[QueryEvalResult] = []
        metric_sums: dict[str, float] = {}
        evaluated = 0

        for case in cases:
            trace = TraceContext(trace_type=TRACE_TYPE_QUERY)
            # 检索阶段：失败置空 retrieved_ids 并隔离（H3 既有语义）。
            try:
                results = self._hybrid_search.search(
                    case.query, top_k=top_k, filters=filters, trace=trace
                )
            except Exception as exc:  # 单条失败隔离。
                logger.warning("eval case failed: %s: %s", case.query, exc)
                per_query.append(
                    QueryEvalResult(
                        query=case.query,
                        retrieved_ids=[],
                        expected_chunk_ids=case.expected_chunk_ids,
                        metrics={},
                        error=str(exc),
                    )
                )
                continue

            retrieved_ids = [r.chunk_id for r in results]

            # 答案生成阶段（EV3）：装配了 answer_generator 才生成；空检索短路不调 LLM。
            answer: str | None = None
            eval_kwargs: dict[str, Any] = {}
            generation_usage: Mapping[str, int] | None = None
            if self._answer_generator is not None:
                selected = self._answer_generator.select(results)
                if not selected:
                    answer = NOT_FOUND_MESSAGE  # 空检索固定未命中文案，不调 LLM。
                    eval_kwargs["contexts"] = []
                else:
                    answer = self._answer_generator.generate(case.query, selected, trace=trace)
                    eval_kwargs["contexts"] = [r.text for r in selected]
                    # 只在真实调用了 generate 后读取（短路分支不读）：
                    # 共享生成器上一题残留的 last_usage 不得串到本条（TUS4）。
                    generation_usage = getattr(self._answer_generator, "last_usage", None)
                eval_kwargs["answer"] = answer
                if case.expected_answer is not None:
                    eval_kwargs["expected_answer"] = case.expected_answer
                if generation_usage:
                    # 传给评估器仅用于 evaluation 阶段 details（RagasEvaluator 消费，
                    # CustomEvaluator 经 **kwargs 忽略）；不改变任何请求行为。
                    eval_kwargs["generation_token_usage"] = dict(generation_usage)

            # 评估阶段：失败保留已检索到的 retrieved_ids 与已生成的 answer（EV3 容错修正）。
            try:
                metrics = self._evaluator.evaluate(
                    case.query,
                    retrieved_ids,
                    case.expected_chunk_ids,
                    top_k=top_k,
                    trace=trace,
                    **eval_kwargs,
                )
                metrics = {k: float(v) for k, v in metrics.items()}
                # judge 用量（TUS4，D8）：RagasEvaluator.evaluate 每题覆盖写
                # last_judge_usage；CompositeEvaluator 聚合成员同名属性（TUR2）；
                # 其余评估器（custom）无此属性 → None。
                judge_usage = getattr(self._evaluator, "last_judge_usage", None)
                per_query.append(
                    QueryEvalResult(
                        query=case.query,
                        retrieved_ids=retrieved_ids,
                        expected_chunk_ids=case.expected_chunk_ids,
                        metrics=metrics,
                        answer=answer,
                        token_usage=_case_token_usage(generation_usage, judge_usage),
                    )
                )
                evaluated += 1
                for key, value in metrics.items():
                    metric_sums[key] = metric_sums.get(key, 0.0) + value
            except Exception as exc:  # 单条失败隔离。
                logger.warning("eval case failed: %s: %s", case.query, exc)
                per_query.append(
                    QueryEvalResult(
                        query=case.query,
                        retrieved_ids=retrieved_ids,
                        expected_chunk_ids=case.expected_chunk_ids,
                        metrics={},
                        error=str(exc),
                        answer=answer,
                        # 评估失败条目也带已花用量（TUF4，D4）：generation 已在
                        # 手；judge 取评估器已计部分（RagasEvaluator 在 finally
                        # 中取出，TUR2 组合层已聚合）。无任何用量时
                        # _case_token_usage 返回 None，to_dict() 不出键（H3/EV3
                        # 契约不变）。检索失败分支无 generation/judge 调用，不变。
                        token_usage=_case_token_usage(
                            generation_usage,
                            getattr(self._evaluator, "last_judge_usage", None),
                        ),
                    )
                )

        aggregate = (
            {key: value / evaluated for key, value in metric_sums.items()}
            if evaluated
            else {}
        )
        return EvalReport(
            total=len(cases),
            evaluated=evaluated,
            failed=len(cases) - evaluated,
            metrics=aggregate,
            per_query=per_query,
            token_usage=_aggregate_token_usage(per_query),
        )


def build_default_evaluator(settings: Settings) -> BaseEvaluator:
    """按 ``evaluation.backends`` 组合评估器（供 scripts/evaluate.py 使用）。"""
    return CompositeEvaluator.from_settings(settings)
